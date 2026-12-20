import ast

from ..diagnostics import diagnostic


def path_of(node):
    if isinstance(node, ast.Name):
        return node.id
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.slice, ast.Constant)
        and (prefix := path_of(node.value))
    ):
        return f"{prefix}[{node.slice.value!r}]"
    if isinstance(node, ast.Attribute) and (prefix := path_of(node.value)):
        return prefix + "." + node.attr
    return ""


class ReceiverScope:
    def assign(self, node, targets, value, annotated=()):
        kind, symbols = self.kind(value)
        if path_of(value) == "self" and self.fields.get(self.class_name):
            kind, symbols = "container", set()
        original_kind = kind
        source_kind, source_symbols, member = self.target(value)
        if source_kind == "receiver" and all(
            member in self.ops[sym] and self.ops[sym][member].kind in {"property", "field"}
            for sym in source_symbols
        ):
            kind, symbols = "projection", source_symbols
        if len(targets) == 1 and isinstance(targets[0], ast.Name):
            annotated = self.declared(targets[0].id) or annotated
        if len(targets) == 1 and path_of(targets[0]).startswith("self."):
            field = self.env.get(path_of(targets[0]))
            if field and field[0] == "receiver":
                annotated = field[1]
        if annotated:
            if kind == "receiver" and not self.can_narrow(symbols, annotated):
                self.error(node, diagnostic("widened_receiver"))
            kind, symbols = "receiver", set(annotated)
        if kind:
            if value is not None and self.qual and self.qual[-1] == self.class_name:
                self.error(node, diagnostic("class_escape"))
            for target in targets:
                path = path_of(target)
                local = isinstance(target, ast.Name) or (
                    kind == "projection" and isinstance(target, ast.Subscript)
                )
                if path and (local or (path in self.env and path.startswith("self."))):
                    previous_kind, previous = self.env.get(path, (kind, set()))
                    if previous_kind != kind:
                        self.error(target, diagnostic("alias_kind", path))
                    self.env[path] = kind, previous | symbols
                else:
                    self.error(node, diagnostic("assignment_escape"))
            if value is not None and (isinstance(value, ast.Call) or not original_kind):
                self.visit(value)
            return
        for target in targets:
            self.visit(target)
        if value is not None:
            self.visit(value)

    def visit_Assign(self, node):
        self.assign(node, node.targets, node.value)

    def annotation(self, node):
        if node is None or self.kind(node)[0] == "type":
            return
        if isinstance(node, (ast.Subscript, ast.BinOp, ast.Tuple, ast.List)):
            for child in ast.iter_child_nodes(node):
                self.annotation(child)
        else:
            self.visit(node)

    def visit_AnnAssign(self, node):
        self.annotation(node.annotation)
        self.assign(node, [node.target], node.value, self.annotated(node.annotation))

    def visit_ClassDef(self, node):
        for expression in (
            *node.decorator_list,
            *node.bases,
            *node.keywords,
            *getattr(node, "type_params", ()),
        ):
            self.visit(expression)
        previous = self.class_name
        self.class_name = node.name
        self.qual.append(node.name)
        fields = {}
        for child in node.body:
            if isinstance(child, ast.AnnAssign):
                symbols = self.annotated(child.annotation)
                if symbols:
                    fields[path_of(child.target)] = symbols
        for slot, symbols in self.slots.items():
            name, field = slot.split(":")
            if name == ".".join(self.qual):
                field_paths = {
                    path_of(n) for n in ast.walk(node) if isinstance(n, (ast.Attribute, ast.Name))
                }
                if "self." + field in field_paths or field in fields:
                    self.seen_slots.add(slot)
                    fields[field] = symbols
        for child in node.body:
            if isinstance(child, ast.FunctionDef) and child.name == "__init__":
                params = {
                    arg.arg: self.slots.get(".".join((*self.qual, child.name)) + ":" + arg.arg)
                    or self.annotated(arg.annotation)
                    for arg in (*child.args.posonlyargs, *child.args.args, *child.args.kwonlyargs)
                }
                for assign in ast.walk(child):
                    if isinstance(assign, (ast.Assign, ast.AnnAssign)) and isinstance(
                        assign.value, ast.Name
                    ):
                        for target in assign.targets if isinstance(assign, ast.Assign) else [assign.target]:
                            path = path_of(target)
                            if path.startswith("self.") and params.get(assign.value.id):
                                fields.setdefault(path[5:], params[assign.value.id])
        self.fields[node.name] = fields
        for child in node.body:
            self.visit(child)
        self.qual.pop()
        self.class_name = previous

    def visit_FunctionDef(self, node):
        args = node.args
        for expression in (
            *node.decorator_list,
            *args.defaults,
            *args.kw_defaults,
            *getattr(node, "type_params", ()),
        ):
            if expression is not None:
                self.visit(expression)
        for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg):
            if arg is not None:
                self.annotation(arg.annotation)
        self.annotation(node.returns)
        outer = self.env
        previous_imports = self.aliases
        self.aliases = dict(previous_imports)
        self.env = dict(outer)
        self.env.update(
            {"self." + n: ("receiver", syms) for n, syms in self.fields.get(self.class_name, {}).items()}
        )
        self.qual.append(node.name)
        for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs):
            self.env.pop(arg.arg, None)
            self.aliases.pop(arg.arg, None)
            syms = self.declared(arg.arg) or self.annotated(arg.annotation)
            if syms:
                self.env[arg.arg] = "receiver", syms
        for child in node.body:
            self.visit(child)
        self.qual.pop()
        self.env = outer
        self.aliases = previous_imports

    visit_AsyncFunctionDef = visit_FunctionDef
