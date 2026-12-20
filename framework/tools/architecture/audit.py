import ast
from collections import defaultdict
from importlib.util import resolve_name

from evolve.formal.source import check_source
from evolve.library.data import Invalid, require

from . import calls, families, interfaces
from .policy import Policy, matches


def source(path, body):
    if path == ".githooks/pre-commit":
        check_source("pre-commit.sh", body)
    else:
        check_source(path, body)


def public_aliases(trees):
    names = defaultdict(set)
    for path, tree in trees.items():
        if not path.endswith("/__init__.py"):
            continue
        package = calls.package_of(path)
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                origin = resolve_name("." * node.level + (node.module or ""), package)
                for item in node.names:
                    names[origin + "." + item.name].add(package + "." + (item.asname or item.name))
    return names


def operations(policy, files, trees):
    aliases = public_aliases(trees)
    grants = defaultdict(list)
    allowed = defaultdict(set)
    for label, row in policy.grants.items():
        owner, member = row["owner"].split(":")
        require(owner in trees, f"Missing governing source {owner}")
        target = calls.module_of(owner) + "." + member
        ops = interfaces.operations(files[owner], row)
        for pattern in row["callers"]:
            sites = [p for p in trees if matches(p, (pattern,))]
            require(sites, f"{label} has no caller at {pattern}")
            for path in sites:
                for public_name in (target, *aliases.get(target, ())):
                    grants[path].append((label, row, public_name, ops))
                    allowed[public_name].add(path)
    return grants, allowed


def review(policy, files, base):
    if base and any(k.startswith("framework/tools/architecture/rules/") for k in base.files):
        original = Policy(base.files)
        problems = interfaces.review_drift(
            original.grants, policy.grants, base.files.__getitem__, files.__getitem__
        )
        require(not problems, "\n".join(problems))


def verify(policy, files, owners, trees, selected=None):
    grants, allowed = operations(policy, files, trees)
    selected = set(trees) if selected is None else selected
    calls.check(policy, owners, trees, allowed, selected)
    for path in sorted(selected):
        try:
            interfaces.check_receivers(
                trees[path], calls.module_of(path), calls.package_of(path), grants.get(path)
            )
        except ValueError as error:
            raise Invalid(f"{path} {error}") from error
    families.check(policy, owners, trees, files, selected)


def tree(files, base=None):
    from .routing import ownership

    policy = Policy(files)
    owners = policy.inventory(files)
    require(
        files[".github/CODEOWNERS"] == ownership(policy), "Align CODEOWNERS with the machine review role"
    )
    trees = {}
    for path, body in files.items():
        if path.startswith("library/"):
            continue
        try:
            source(path, body)
            if path.startswith("framework/evolve/") and path.endswith(".py"):
                trees[path] = ast.parse(body, filename=path)
        except (ValueError, SyntaxError) as error:
            raise Invalid(f"{path} {error}") from error
    review(policy, files, base)
    verify(policy, files, owners, trees)
    return owners
