import ast
from importlib.util import resolve_name

from evolve.library.data import require

DRIVERS = {"cli", "protocol", "providers"}
RULES = {
    "library": DRIVERS | {"runtime", "probe", "worker", "gate"},
    "formal": DRIVERS | {"probe", "worker", "gate"},
    "runtime": DRIVERS | {"probe", "gate"},
    "providers": {"cli", "protocol", "gate", "probe"},
    "protocol": {"cli", "providers", "gate", "probe"},
}
CONFIG = {"os.environ", "os.environb", "os.getenv", "os.getenvb", "sys.argv", "sys.orig_argv"}
DYNAMIC = {
    "__import__",
    "eval",
    "exec",
    "builtins.__import__",
    "builtins.exec",
    "builtins.eval",
    "importlib.import_module",
}


def imports(tree, package):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for key in node.names:
                name = key.name.partition(".")[0]
                yield key.asname or name, key.name if key.asname else name, key.name
        if isinstance(node, ast.ImportFrom):
            root = resolve_name("." * node.level + (node.module or ""), package)
            for key in node.names:
                require(key.name != "*", "Import named dependencies")
                value = f"{root}.{key.name}"
                yield key.asname or key.name, value, value


def references(expr, aliases):
    if isinstance(expr, ast.Name):
        return aliases.get(expr.id, {expr.id})
    if isinstance(expr, ast.Attribute):
        return {x + "." + expr.attr for x in references(expr.value, aliases)}
    return ()


def architecture(path, source):
    if path.parts[:2] != ("framework", "evolve") or path.suffix != ".py":
        return
    role = path.parts[2] if len(path.parts) > 3 else ""
    package = ".".join(path.parts[1:-1])
    tree = ast.parse(source)
    aliases = {}
    for key, name, target in imports(tree, package):
        aliases.setdefault(key, set()).add(name)
        root, _, tail = target.partition(".")
        if root == "evolve":
            dest = tail.partition(".")[0]
            require(dest not in RULES.get(role, ()), f"{role} depends on {dest}")
        require(root not in {"tests", "tools"}, "Runtime depends on development tools")
        if role in RULES:
            require(root != "argparse", "CLI options belong at the application boundary")
        if role in {"library", "formal"}:
            require(
                root not in {"torch", "transformers", "vllm", "sglang"},
                "Library depends on a model adapter",
            )
    protected = role not in {"formal", "cli"}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Name, ast.Attribute, ast.Call)):
            continue
        names = set(references(node, aliases))
        if isinstance(node, ast.Call):
            called = set(references(node.func, aliases))
            require(not called.intersection(DYNAMIC), f"Dynamic code on line {node.lineno}")
            if "getattr" in called and len(node.args) > 1:
                roots = set(references(node.args[0], aliases)).intersection({"os", "sys", "builtins"})
                if roots:
                    attr = node.args[1]
                    require(
                        isinstance(attr, ast.Constant) and isinstance(attr.value, str),
                        "Computed host input",
                    )
                    names.update(f"{r}.{attr.value}" for r in roots)
                    require(not names.intersection(DYNAMIC), "Dynamic code lookup")
        if protected:
            require(not names.intersection(CONFIG), f"Undeclared process input on line {node.lineno}")
