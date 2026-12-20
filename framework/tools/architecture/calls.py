import ast
import sys
from pathlib import PurePosixPath

from evolve.library.data import require

from .inspection.references import References
from .policy import matches

DYNAMIC = {
    "eval",
    "exec",
    "compile",
    "globals",
    "locals",
    "__import__",
    "builtins.eval",
    "builtins.exec",
    "builtins.compile",
    "builtins.__import__",
    "runpy",
    "importlib.util.spec_from_file_location",
    "importlib.util.module_from_spec",
    "importlib.machinery",
    "sys.modules",
}
ENVIRONMENT = {"os.environ", "os.environb", "os.getenv", "os.getenvb"}
PROCESSES = {
    "subprocess",
    "os.execv",
    "os.execl",
    "os.system",
    "os.popen",
    "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell",
    "ctypes",
}
NETWORK = {
    "socket",
    "urllib.request",
    "asyncio.open_connection",
    "asyncio.start_server",
    "http.client",
    "ssl",
}
LOADERS = {"importlib.import_module"}
DISCOVER = "importlib.metadata.entry_points"


def module_of(path):
    parts = PurePosixPath(path).relative_to("framework").with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def package_of(path):
    return ".".join(PurePosixPath(path).parent.relative_to("framework").parts)


def contains(name, prefixes):
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


def _global(body):
    for node in body:
        yield node
        if isinstance(node, ast.Try):
            yield from _global(node.body)
            yield from _global(node.orelse)
            for handler in node.handlers:
                yield from _global(handler.body)
        if isinstance(node, ast.If):
            yield from _global(node.body)
            yield from _global(node.orelse)


def exports(tree):
    names = {}
    for node in _global(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names[node.name] = node
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for key in node.names:
                names[key.asname or key.name.split(".")[0]] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                        names[name.id] = node
    return names


class Uses(References):
    def __init__(self, package, rights):
        super().__init__(package)
        self.rights = rights

    def visit_Call(self, node):
        name = self.name(node.func)
        if name == DISCOVER:
            selection = [kw.value for kw in node.keywords if kw.arg == "group"]
            require(
                len(selection) == 1
                and isinstance(selection[0], ast.Constant)
                and selection[0].value in self.rights.get("entry_points", ()),
                f"Line {node.lineno} asks for an unowned plugin family",
            )
        if isinstance(node.func, ast.Attribute) and node.func.attr in (
            "add_argument",
            "add_parser",
            "add_subparsers",
            "add_argument_group",
        ):
            require(
                self.rights.get("options"), f"Line {node.lineno} declares an option outside its command"
            )
        if name and contains(name, ENVIRONMENT) and "*" not in self.rights.get("environment", ()):
            self.check_key(node, node.args[0] if node.args else None)
        super().visit_Call(node)

    def visit_Subscript(self, node):
        name = self.name(node.value)
        if name in ENVIRONMENT and "*" not in self.rights.get("environment", ()):
            self.check_key(node, node.slice)
        self.generic_visit(node)

    def check_key(self, node, expr):
        require(
            (isinstance(expr, ast.Constant) and expr.value in self.rights.get("environment", ()))
            or (
                isinstance(expr, (ast.Name, ast.Attribute))
                and "$" + ast.unparse(expr) in self.rights.get("environment", ())
            ),
            f"Line {node.lineno} reads an unregistered environment variable",
        )


def allowed(name, owner, module, modules, rights):
    role = owner.role
    if ".*" in name and name in rights.get("dynamic_attributes", ()):
        return True
    if contains(name, DYNAMIC) or "*" in name or ".__dict__" in name:
        return False
    if name == "getattr" or name == "vars":
        return True
    if contains(name, LOADERS):
        return rights.get("loading")
    if contains(name, ENVIRONMENT):
        return rights.get("environment")
    if contains(name, {"sys.argv", "sys.orig_argv"}):
        return rights.get("arguments")
    if contains(name, PROCESSES):
        return rights.get("process")
    if name == "http.client.HTTPException":
        return True
    if contains(name, NETWORK):
        return rights.get("network")
    if contains(name, {"argparse"}):
        return rights.get("options")
    if name == DISCOVER:
        return rights.get("entry_points")
    root = name.split(".")[0]
    if root in sys.stdlib_module_names:
        return True
    if root in role.external or any(
        name.startswith("@") and dict(owner.bindings).get(name[1:]) == root for name in role.external
    ):
        return True
    if root != "evolve":
        return False
    key = name
    while key and key not in modules:
        key = key.rpartition(".")[0]
    if key and (key == module or owner == modules[key]):
        return True
    if key == name or not key:
        return any(api.startswith(name + ".") for api in role.access)
    prefix, _, rest = name[len(key) + 1 :].partition(".")
    if key + "." + prefix not in role.access:
        return False
    return not any(part.startswith("_") for part in rest.split("."))


def check(policy, owners, trees, grants, selected):
    modules = {
        module_of(p): owner
        for p, owner in owners.items()
        if p.endswith(".py") and p.startswith("framework/evolve/")
    }
    files = {module_of(p): p for p in trees if p.startswith("framework/evolve/")}
    require(len(files) == len(trees), "Ambiguous package or module")
    public = {module: exports(trees[path]) for module, path in files.items()}
    if len(selected) == len(trees):
        for role in policy.roles.values():
            for endpoint in role.access:
                prefix, _, name = endpoint.rpartition(".")
                require(
                    name in public.get(prefix, {}), f"{role.name} references an absent operation {endpoint}"
                )
    for module, path in files.items():
        if path not in selected:
            continue
        owner = owners[path]
        rights = {
            k: v
            for pattern, grant in policy.authority.items()
            if matches(path, (pattern,))
            for k, v in grant.items()
        }
        if owner.role.name == "cli":
            rights = dict(rights, options=True)
        visitor = Uses(package_of(path), rights)
        tree = trees[path]
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                visitor.visit(node)
        try:
            visitor.visit(tree)
        except (ImportError, ValueError) as error:
            raise ValueError(f"{path} {error}") from error
        for line, name in sorted(visitor.edges | visitor.calls):
            for target, accepted in grants.items():
                if name == target or name.startswith(target + "."):
                    require(
                        module == target.rpartition(".")[0]
                        or (
                            module == target.rsplit(".", 2)[0]
                            and path.endswith("/__init__.py")
                            and name == target
                        )
                        or path in accepted,
                        f"{path}:{line} no caller permission for {target}",
                    )
            require(
                allowed(name, owner, module, modules, rights),
                f"{path}:{line} {owner.role.name} has no grant for {name}",
            )
            origin, _, member = name.rpartition(".")
            if origin in public and name not in modules and origin != module:
                require(member in public[origin], f"{path}:{line} {name} has no definition")
