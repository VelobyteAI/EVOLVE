import ast

from tools.architecture.diagnostics import diagnostic
from tools.architecture.inspection.references import References

from .scope import ReceiverScope, path_of


class ReceiverUses(ReceiverScope, References):
    def __init__(self, tree, module, package, grants, helpers):
        super().__init__(package)
        self.module = module
        self.ops = {}
        self.slots = {}
        self.calls_on_receivers = set()
        for _role, row, symbol, ops in grants:
            self.ops.setdefault(symbol, {}).update(ops)
            for selector in row.get("receivers", []):
                narrowed = f"{symbol} [{selector}]"
                self.ops.setdefault(narrowed, {}).update(ops)
                self.slots.setdefault(selector, set()).add(narrowed)
        self.seen_slots = set()
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.visit(node)
        self.helpers = helpers
        self.env = {}
        self.qual = []
        self.issues = []
        self.fields = {}
        self.class_name = ""

    def error(self, node, message):
        self.issues.append((node.lineno, message))

    def declared(self, name):
        slot = ".".join(self.qual) + ":" + name
        if slot in self.slots:
            self.seen_slots.add(slot)
        return self.slots.get(slot, set())

    def symbol(self, name):
        prefix, _, suffix = name.partition(".")
        symbol = self.aliases.get(prefix, self.module + "." + prefix)
        return symbol + ("." + suffix if suffix else "")

    def annotated(self, annotation):
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            try:
                annotation = ast.parse(annotation.value, mode="eval").body
            except SyntaxError:
                return set()
        if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
            return self.annotated(annotation.left) | self.annotated(annotation.right)
        if isinstance(annotation, ast.Subscript) and path_of(annotation.value).split(".")[-1] == "Optional":
            return self.annotated(annotation.slice)
        name = self.symbol(path_of(annotation))
        return {name} if name in self.ops and "" not in self.ops[name] else set()

    def kind(self, node):
        path = path_of(node)
        prefix, dot, suffix = path.partition(".")
        if dot and self.env.get(prefix, ("",))[0] == "container":
            path = "self." + suffix
        if path in self.env:
            return self.env[path]
        if isinstance(node, ast.Call):
            kind, syms = self.kind(node.func)
            if kind == "type":
                return "receiver", syms
        symbol = self.symbol(path) if path else ""
        if symbol in self.ops:
            return ("function" if "" in self.ops[symbol] else "type"), {symbol}
        return "", set()

    def target(self, node):
        if isinstance(node, ast.Attribute):
            kind, symbols = self.kind(node.value)
            if kind in {"receiver", "type", "function", "projection"}:
                return kind, symbols, node.attr
        return "", set(), ""

    def access(self, node, kind, symbols, member, call=None):
        if kind == "projection":
            self.error(node, diagnostic("projected_access", member))
            return
        for symbol in sorted(symbols):
            if kind == "receiver" and call is not None:
                self.calls_on_receivers.add((symbol, member))
            op = self.ops[symbol].get(member)
            if not op:
                self.error(node, diagnostic("unapproved_member", symbol, kind, member or "__call__"))
            elif op.kind == "constructor" and not (call and self.kind(call.func)[0] == "type"):
                self.error(node, diagnostic("constructor_only", symbol))
            elif kind == "type" and op.kind in {"method", "property", "field"}:
                self.error(node, diagnostic("instance_required", symbol, member))
            elif call is None and op.kind not in {"property", "field"}:
                self.error(node, diagnostic("escaped_call", symbol, member))
            elif call is not None and op.kind in {"property", "field"}:
                self.error(node, diagnostic("readonly_property", symbol, member))
            elif call is not None and (problem := op.argument_error(call)):
                self.error(node, diagnostic("call_arguments", symbol, member, problem))

    def visit_Call(self, node):
        kind, symbols, member = self.target(node.func)
        if kind:
            self.access(node.func, kind, symbols, member, node)
            if isinstance(node.func.value, ast.Call):
                self.visit(node.func.value)
        else:
            kind, symbols = self.kind(node.func)
            if kind in {"type", "function", "receiver"}:
                member = {"type": "__init__", "function": "", "receiver": "__call__"}[kind]
                self.access(node.func, kind, symbols, member, node)
            else:
                self.visit(node.func)
        helper = self.helpers.get(node.func.id) if isinstance(node.func, ast.Name) else None
        positional = [*helper.args.posonlyargs, *helper.args.args] if helper else []
        keywords = {arg.arg: arg for arg in (*helper.args.args, *helper.args.kwonlyargs)} if helper else {}
        expanded = False
        for index, item in enumerate(node.args):
            expanded |= isinstance(item, ast.Starred)
            parameter = positional[index] if not expanded and index < len(positional) else None
            self.argument(item, parameter, helper)
        for keyword in node.keywords:
            self.argument(keyword.value, keywords.get(keyword.arg), helper)

    def can_narrow(self, actual, expected):
        return bool(expected) and all(
            source.partition(" ")[0] == target.partition(" ")[0]
            and self.ops[target].keys() <= self.ops[source].keys()
            for source in actual
            for target in expected
        )

    def argument(self, node, parameter, helper):
        kind, symbols = self.kind(node)
        if parameter and kind == "receiver":
            expected = self.slots.get(f"{helper.name}:{parameter.arg}") or self.annotated(
                parameter.annotation
            )
            if self.can_narrow(symbols, expected):
                return
        self.visit(node)

    def visit_Attribute(self, node):
        if self.kind(node)[0] == "receiver":
            self.error(node, diagnostic("escaped_receiver", path_of(node)))
            return
        kind, symbols, member = self.target(node)
        if kind:
            if not isinstance(node.ctx, ast.Load):
                self.error(node, diagnostic("member_write", member))
                return
            self.access(node, kind, symbols, member)
            if isinstance(node.value, ast.Call):
                self.visit(node.value)
            return
        outer_kind, outer_symbols, first = self.target(node.value)
        if outer_kind:
            self.error(
                node, diagnostic("nested_receiver", first, node.attr, ", ".join(sorted(outer_symbols)))
            )
            return
        self.visit(node.value)

    def visit_Name(self, node):
        kind, _ = self.kind(node)
        if kind in {"receiver", "type"} and isinstance(node.ctx, ast.Load):
            self.error(node, diagnostic("escaped_reference", node.id, kind))
