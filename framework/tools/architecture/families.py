import ast
import tomllib
from collections import defaultdict
from pathlib import PurePosixPath

from evolve.library.data import require

from .calls import exports, package_of
from .inspection.identities import inspect_names, normalize
from .inspection.references import References
from .interfaces import supports_call
from .policy import shape

DISCOVERY = "evolve.architecture.discovery.members"


def collector(path, tree, rule):
    visitor = References(package_of(path))
    visitor.visit(tree)
    found = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and visitor.name(node.func) == DISCOVERY
    ]
    if not rule:
        require(not found, f"{path} registers a second discovery route")
        return
    assignments = [
        s
        for s in tree.body
        if isinstance(s, ast.Assign)
        and len(s.targets) == 1
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id == rule["variable"]
    ]
    require(
        len(found) == 1 and len(assignments) == 1 and assignments[0].value is found[0],
        f"{path} must collect one declared family",
    )
    call = found[0]
    require(
        len(call.args) == 4
        and not call.keywords
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id == "__file__"
        and isinstance(call.args[1], ast.Name)
        and call.args[1].id == "__package__",
        f"{path} requires local member discovery",
    )
    pattern, entry = map(ast.literal_eval, call.args[2:])
    expected = rule["exports"]
    entrypoint = expected[0] if len(expected) == 1 else tuple(expected)
    require(pattern == rule["pattern"] and entry == entrypoint, f"{path} changed its member contract")


def member_name(path, rule):
    root = PurePosixPath(rule["collector"]).parent
    pattern = rule["pattern"]
    match = shape(str(root / pattern)).fullmatch(path)
    if not match or path == rule["collector"] or (pattern == "*.py" and path.endswith("/__init__.py")):
        return None
    key = next(
        value
        for glob, value in zip(
            reversed(pattern.split("/")), reversed(PurePosixPath(path).parts), strict=False
        )
        if glob.startswith("*")
    )
    return key.removesuffix(".py")


def member(path, tree, rule, files):
    public = exports(tree)
    for name in rule["exports"]:
        require(
            name in public and not isinstance(public[name], (ast.Import, ast.ImportFrom)),
            f"{path} must define {name}",
        )
    for name, count in rule.get("arity", {}).items():
        require(supports_call(public[name], count), f"{path} must accept {count} arguments for {name}")
    if name := rule.get("factory"):
        require(isinstance(public.get(name), ast.FunctionDef), f"{path} must implement the factory {name}")
        if argument := rule.get("argument"):
            fn = public[name]
            require(ast.unparse(fn.args) == argument, f"{path} must accept only {argument}")
    if path.endswith("/modeling.py"):
        target = PurePosixPath(path).parent
        metadata = tomllib.loads(files[str(target / "model.toml")].decode())
        require(
            metadata["model"]["model"] == target.name,
            f"{path} model declaration should match its owning directory",
        )
    if values := rule.get("defaults"):
        statement = public[rule["exports"][0]]
        require(
            isinstance(statement, (ast.Assign, ast.AnnAssign)) and isinstance(statement.value, ast.Call),
            f"{path} must define its program record",
        )
        if record := rule.get("record"):
            require(
                isinstance(statement.value.func, ast.Name) and statement.value.func.id == record,
                f"{path} must supply a {record} record",
            )
        settings = {k.arg: k.value for k in statement.value.keywords}
        require(
            None not in settings and len(settings) == len(statement.value.keywords),
            f"{path} needs explicit settings",
        )
        for default in values:
            if default in settings:
                value = settings[default]
                require(
                    isinstance(value, ast.Constant) and type(value.value) is bool,
                    f"{path} must declare its default flag",
                )
        enabled = [k for k in values if k in settings and settings[k].value]
        if unique := rule.get("unique_value"):
            if unique in settings:
                value = settings[unique]
                require(
                    isinstance(value, ast.Constant) and type(value.value) is int and value.value > 0,
                    f"{path} needs a positive {unique}",
                )
                enabled.append(unique)
        return enabled
    if default := rule.get("default"):
        statement = public.get(default)
        require(
            isinstance(statement, (ast.Assign, ast.AnnAssign))
            and isinstance(statement.value, ast.Constant)
            and type(statement.value.value) is bool,
            f"{path} must declare the default flag",
        )
        return statement.value.value
    return False


def check(policy, owners, trees, files, selected=None):
    registrations = {row["collector"]: row for row in policy.families.values()}
    require(
        len(registrations) == len(policy.families) and registrations.keys() <= trees.keys(),
        "Missing or ambiguous family collector",
    )
    names = defaultdict(set)
    for path, tree in trees.items():
        if path.startswith("framework/evolve/"):
            collector(path, tree, registrations.get(path))
    for label, rule in policy.families.items():
        keys = set()
        defaults = 0
        counts = defaultdict(int)
        for path, tree in trees.items():
            if not (name := member_name(path, rule)):
                continue
            require(name.isidentifier(), f"{path} is not a discoverable Python name")
            key = normalize(name)
            require(key and key not in keys, f"{path} duplicates an existing member")
            keys.add(key)
            names[key].add(owners[path])
            result = member(path, tree, rule, files)
            if rule.get("defaults"):
                for value in result:
                    counts[value] += 1
            else:
                defaults += result
        require(keys, f"No members for {label}")
        for default in rule.get("defaults", ()):
            require(counts[default] == 1, f"One {label} member must supply {default}")
        if unique := rule.get("unique_value"):
            require(counts[unique] == 1, f"One {label} member must declare {unique}")
        if "default" in rule:
            require(defaults == 1, f"One {label} member must supply the default")
    for path, tree in trees.items():
        if path.startswith("framework/evolve/") and (selected is None or path in selected):
            inspect_names(path, tree, owners, names, registrations)
