import ast
from importlib.util import resolve_name


class References(ast.NodeVisitor):
    def __init__(self, package):
        self.package = package
        self.aliases = {}
        self.edges = set()
        self.calls = set()

    def name(self, node):
        if isinstance(node, ast.Name):
            return self.aliases.get(
                node.id,
                node.id
                if node.id
                in ("getattr", "__import__", "eval", "exec", "compile", "globals", "locals", "vars")
                else None,
            )
        if isinstance(node, ast.Attribute):
            base = self.name(node.value)
            if base:
                return base + "." + node.attr
        if (
            isinstance(node, ast.Call)
            and self.name(node.func) in ("getattr", "builtins.getattr")
            and len(node.args) >= 2
        ):
            owner = self.name(node.args[0])
            field = node.args[1]
            if owner:
                if isinstance(field, ast.Constant) and isinstance(field.value, str):
                    return owner + "." + field.value
                return owner + ".*"

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and (value := self.name(node)):
            self.edges.add((node.lineno, value))

    def visit_Import(self, node):
        for a in node.names:
            self.edges.add((node.lineno, a.name))
            first = a.name.split(".")[0]
            self.aliases[a.asname or first] = a.name if a.asname else first

    def visit_ImportFrom(self, node):
        module = resolve_name("." * node.level + (node.module or ""), self.package)
        for a in node.names:
            name = module + "." + a.name
            self.edges.add((node.lineno, name))
            self.aliases[a.asname or a.name] = name

    def visit_Attribute(self, node):
        name = self.name(node)
        if name:
            self.edges.add((node.lineno, name))
        else:
            self.generic_visit(node)

    def visit_Call(self, node):
        name = self.name(node.func)
        if name:
            self.calls.add((node.lineno, name))
        if target := self.name(node):
            self.edges.add((node.lineno, target))
        builtin = isinstance(node.func, ast.Name) and node.func.id == "__import__"
        if node.args and (builtin or name in ("importlib.import_module", "builtins.__import__")):
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                package = self.package
                if (
                    len(node.args) > 1
                    and isinstance(node.args[1], ast.Constant)
                    and name == "importlib.import_module"
                ):
                    package = node.args[1].value
                self.edges.add((node.lineno, resolve_name(arg.value, package)))
        self.generic_visit(node)

    def visit_Assign(self, node):
        self.generic_visit(node)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.aliases[target.id] = self.name(node.value)

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        if isinstance(node.target, ast.Name):
            self.aliases[node.target.id] = self.name(node.value)

    def visit_NamedExpr(self, node):
        self.generic_visit(node)
        if isinstance(node.target, ast.Name):
            self.aliases[node.target.id] = self.name(node.value)

    def visit_FunctionDef(self, node):
        prior = self.aliases
        self.aliases = prior.copy()
        args = node.args
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if arg:
                self.aliases.pop(arg.arg, None)
        self.generic_visit(node)
        self.aliases = prior

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        prior, self.aliases = self.aliases, self.aliases.copy()
        self.generic_visit(node)
        self.aliases = prior
