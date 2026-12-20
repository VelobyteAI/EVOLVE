import ast
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from inspect import Parameter, Signature
from pathlib import PurePosixPath

from tools.architecture.diagnostics import diagnostic
from tools.architecture.inspection.receivers import ReceiverUses


def parse(rows):
    if not isinstance(rows, dict):
        raise ValueError(diagnostic("named_interfaces"))
    for name, row in rows.items():
        if not isinstance(row, dict) or set(row) - {
            "owner",
            "callers",
            "members",
            "receivers",
            "revision",
            "required_calls",
        }:
            raise ValueError(diagnostic("interface_field", name))
        owner = row.get("owner", "")
        if not re.fullmatch(r"(?:[\w-]+/)*\w+\.py:[A-Za-z_]\w*", owner):
            raise ValueError(diagnostic("interface_symbol", name))
        for field in ("callers", "members", "receivers", "required_calls"):
            values = row.get(field, [] if field in ("receivers", "required_calls") else None)
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError(diagnostic("interface_list", name, field))
        if not set(row.get("required_calls", ())) <= set(row["members"]):
            raise ValueError(diagnostic("interface_members", name))
        if not row["callers"] or any(
            not p.endswith(".py") or PurePosixPath(p).is_absolute() or ".." in PurePosixPath(p).parts
            for p in row["callers"]
        ):
            raise ValueError(diagnostic("interface_callers", name))
        if any(
            not s.isidentifier() or (s.startswith("_") and s not in ("__init__", "__call__"))
            for s in row["members"]
        ):
            raise ValueError(diagnostic("interface_members", name))
        if any(not re.fullmatch(r"(?:\w+\.)*\w+:\w+", v) for v in row.get("receivers", [])):
            raise ValueError(diagnostic("interface_receiver", name))
        if type(row.get("revision", 1)) is not int or row.get("revision", 1) < 1:
            raise ValueError(diagnostic("interface_revision", name))
    return rows


@dataclass(frozen=True)
class Operation:
    kind: str
    signature: Signature
    declaration: str

    def argument_error(self, node):
        args = [None for value in node.args if not isinstance(value, ast.Starred)]
        kwargs = {k.arg: None for k in node.keywords if k.arg is not None}
        expanded = len(args) != len(node.args) or len(kwargs) != len(node.keywords)
        try:
            bind = self.signature.bind_partial if expanded else self.signature.bind
            bind(*args, **kwargs)
        except TypeError as exc:
            return str(exc)
        return None


def _operation(node, kind):
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    params = []
    for i, arg in enumerate(positional):
        default = None if i >= len(positional) - len(args.defaults) else Parameter.empty
        mode = Parameter.POSITIONAL_ONLY if i < len(args.posonlyargs) else Parameter.POSITIONAL_OR_KEYWORD
        params.append(Parameter(arg.arg, mode, default=default))
    if kind in ("method", "constructor", "class", "property") and params:
        params.pop(0)
    if args.vararg:
        params.append(Parameter(args.vararg.arg, Parameter.VAR_POSITIONAL))
    for arg, value in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        default = Parameter.empty if value is None else None
        params.append(Parameter(arg.arg, Parameter.KEYWORD_ONLY, default=default))
    if args.kwarg:
        params.append(Parameter(args.kwarg.arg, Parameter.VAR_KEYWORD))
    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return Operation(kind, Signature(params), f"{prefix}{node.name}({ast.unparse(args)}){returns}")


@cache
def _owner(source, symbol):
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.parse(source).body:
        if getattr(node, "name", None) != symbol:
            continue
        if isinstance(node, funcs):
            return False, {"": _operation(node, "function")}
        if isinstance(node, ast.ClassDef):
            ops = {}
            for member in node.body:
                if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                    ops[member.target.id] = Operation("field", Signature(), ast.unparse(member))
                elif isinstance(member, funcs):
                    decorators = {ast.unparse(d).split(".")[-1] for d in member.decorator_list}
                    kind = (
                        "constructor"
                        if member.name == "__init__"
                        else "static"
                        if "staticmethod" in decorators
                        else "class"
                        if "classmethod" in decorators
                        else "property"
                        if "property" in decorators
                        else "method"
                    )
                    ops[member.name] = _operation(member, kind)
            return True, ops
    raise ValueError(diagnostic("local_owner", symbol))


def operations(source, row):
    symbol = row["owner"].split(":")[1]
    is_class, all_ops = _owner(source, symbol)
    selected = row["members"]
    if not is_class and selected:
        raise ValueError(diagnostic("function_members", symbol))
    if is_class and not selected:
        raise ValueError(diagnostic("class_members", symbol))
    result = {}
    for key in selected if is_class else [""]:
        if key not in all_ops:
            raise ValueError(diagnostic("declared_operation", symbol, key))
        result[key] = all_ops[key]
    return result


def review_drift(before, after, old_source, new_source):
    errors = []
    for name in before.keys() & after.keys():
        old, new = before[name], after[name]
        if old["owner"] != new["owner"]:
            continue
        path = new["owner"].split(":")[0]
        old_ops = operations(old_source(path), old)
        new_ops = operations(new_source(path), new)
        for key in old_ops.keys() & new_ops.keys():
            if old_ops[key] != new_ops[key] and new.get("revision", 1) <= old.get("revision", 1):
                errors.append(
                    diagnostic(
                        "signature_change",
                        name,
                        old_ops[key].kind,
                        old_ops[key].declaration,
                        new_ops[key].kind,
                        new_ops[key].declaration,
                    )
                )
    return errors


def _helpers(tree):
    names = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names[node.name] += 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names[node.id] += 1
        elif isinstance(node, ast.arg):
            names[node.arg] += 1
        elif isinstance(node, ast.alias):
            names[node.asname or node.name.split(".")[0]] += 1
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            names[node.name] += 1
        elif isinstance(node, ast.MatchMapping):
            names[node.rest] += 1
    return {
        fn.name: fn
        for fn in tree.body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not fn.decorator_list
        and names[fn.name] == 1
    }


def check_receivers(tree, module, package, grants):
    if not grants:
        return
    visitor = ReceiverUses(tree, module, package, grants, _helpers(tree))
    visitor.visit(tree)
    for slot in sorted(visitor.slots.keys() - visitor.seen_slots):
        visitor.issues.append((1, diagnostic("missing_slot", slot)))
    for _, row, symbol, _ops in grants:
        for selector in row.get("receivers", ()):
            for member in row.get("required_calls", ()):
                if (f"{symbol} [{selector}]", member) not in visitor.calls_on_receivers:
                    visitor.issues.append((1, diagnostic("missing_slot", selector + "." + member)))
    if visitor.issues:
        line, message = min(visitor.issues)
        raise ValueError(f"Line {line} {message}")


def supports_call(node, arity):
    if not isinstance(node, ast.FunctionDef):
        return False
    try:
        _operation(node, "function").signature.bind(*[None] * arity)
    except TypeError:
        return False
    return True
