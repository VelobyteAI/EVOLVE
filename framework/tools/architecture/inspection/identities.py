import ast
import re

from evolve.library.data import require


def normalize(value):
    return re.sub("[^a-z0-9]", "", value.lower())


def _selector(node):
    if isinstance(node, ast.Subscript):
        node = node.slice
    key = getattr(node, "id", None) or getattr(node, "attr", None) or getattr(node, "value", None)
    return isinstance(key, str) and key.lower().split("_")[-1].removesuffix("s") in {
        "backend",
        "kernel",
        "variant",
        "predictor",
        "engine",
        "name",
        "provider",
        "adapter",
        "model",
        "hardware",
        "tree",
        "tool",
        "workload",
        "speculator",
        "route",
        "language",
        "serve",
        "load",
        "producer",
    }


def _factory(node, symbols):
    if isinstance(node, ast.Lambda):
        return True
    if isinstance(node, ast.Name):
        return node.id in symbols or node.id.startswith("_") or node.id[:1].isupper()
    if isinstance(node, ast.Attribute):
        return isinstance(node.value, ast.Name) and node.value.id != "self"
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_factory(item, symbols) for item in node.elts)
    if isinstance(node, ast.Dict):
        return any(_factory(item, symbols) for item in node.values)
    if isinstance(node, ast.Call):
        return _factory(node.func, symbols)
    return False


def _uses(tree, declaration):
    nodes = list(ast.walk(tree))
    symbols = {
        n.name for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    symbols.update(n.asname or n.name for n in nodes if isinstance(n, ast.alias))
    tables = {n.value for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))}
    for node in nodes:
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if declaration or _factory(value, symbols):
                    yield key, True
        elif isinstance(node, (ast.Return, ast.Yield, ast.YieldFrom)):
            yield node.value, False
        elif isinstance(node, ast.Lambda):
            yield node.body, False
        elif isinstance(node, ast.IfExp):
            yield node.body, False
            yield node.orelse, False
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in [*node.args.defaults, *node.args.kw_defaults]:
                yield default, False
        elif isinstance(node, ast.Compare):
            for left, right in zip([node.left, *node.comparators], node.comparators, strict=False):
                if _selector(left):
                    yield right, False
                if _selector(right):
                    yield left, False
        elif isinstance(node, ast.Match) and _selector(node.subject):
            for case in node.cases:
                for pattern in ast.walk(case.pattern):
                    if isinstance(pattern, ast.MatchValue):
                        yield pattern.value, False
        elif isinstance(node, ast.Subscript) and _selector(node.value):
            yield node.slice, False
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Subscript) and (
                    (
                        isinstance(node.value, (ast.Name, ast.Attribute, ast.Lambda))
                        and _factory(node.value, symbols)
                    )
                    or _selector(target.value)
                ):
                    yield target.slice, True
                elif _selector(target) or (
                    isinstance(target, ast.Name) and isinstance(node.value, ast.Constant)
                ):
                    yield node.value, False
        elif isinstance(node, ast.Call):
            if _selector(node.func):
                for argument in node.args:
                    yield argument, False
            for keyword in node.keywords:
                if not keyword.arg:
                    continue
                if isinstance(node.func, ast.Name) and node.func.id == "dict":
                    if (
                        node in tables
                        or _factory(keyword.value, symbols)
                        or (not node.args and isinstance(keyword.value, ast.Constant))
                    ):
                        yield ast.copy_location(ast.Constant(keyword.arg), keyword), True
                if _selector(ast.Name(id=keyword.arg)):
                    yield keyword.value, False


def inspect_names(path, tree, owners, names, collectors):
    for node, table in _uses(tree, path in collectors):
        values = node.elts if isinstance(node, (ast.Tuple, ast.Set, ast.List)) else [node]
        for literal in values:
            if not isinstance(literal, ast.Constant) or type(literal.value) is not str:
                continue
            key = normalize(literal.value)
            if key in names and owners[path] not in names[key]:
                kind = "enumerates" if table else "selects"
                require(
                    False,
                    f"{path}:{literal.lineno} {kind} a specific member {literal.value!r} outside its owner",
                )
