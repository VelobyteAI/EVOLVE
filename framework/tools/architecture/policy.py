import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import PurePosixPath

from evolve.library.data import fields, require

from . import interfaces

ROOT = "framework/tools/architecture/rules/"
VARIABLE = re.compile(r"\{([a-z][a-z0-9_]*)\}|\*")


def strings(row, key):
    data = row.get(key, [])
    require(
        type(data) is list and all(type(item) is str and item.strip() for item in data),
        f"Expected {key} names",
    )
    require(len(set(data)) == len(data), f"Repeated {key} entry")
    return tuple(data)


def qualify(root, pattern):
    path = PurePosixPath(pattern)
    require(
        not path.is_absolute() and ".." not in path.parts and path.as_posix() == pattern,
        f"Invalid shape {pattern}",
    )
    return (root / path).as_posix()


@cache
def shape(pattern):
    parts = []
    for term in pattern.split("/"):
        body = ""
        offset = 0
        for match in VARIABLE.finditer(term):
            body += re.escape(term[offset : match.start()])
            symbol = match[1]
            if symbol:
                body += rf"(?P<{symbol}>[a-z][a-z0-9_]*)"
            elif term.endswith(".py"):
                body += r"(?:[a-z][a-z0-9_]*|__init__|__main__)"
            else:
                body += r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*"
            offset = match.end()
        parts.append(body + re.escape(term[offset:]))
    return re.compile("/".join(parts))


def matches(path, patterns):
    return any(shape(p).fullmatch(path) for p in patterns)


@dataclass(frozen=True)
class Role:
    name: str
    purpose: str
    shapes: tuple
    required: tuple
    access: frozenset
    external: tuple
    companions: tuple
    review: str = "human"

    @classmethod
    def read(cls, key, row, base):
        fields(row, ("purpose", "files"), ("required", "calls", "external", "companions", "review"))
        review = row.get("review", "human")
        require(review in ("human", "machine"), f"Invalid review boundary for {key}")
        patterns = tuple(qualify(base, path) for path in strings(row, "files"))
        required = tuple(qualify(base, path) for path in strings(row, "required"))
        companions = tuple(qualify(base, path) for path in strings(row, "companions"))
        require(
            patterns and type(row["purpose"]) is str and row["purpose"].strip(),
            f"Missing responsibility for {key}",
        )
        require(all(matches(path, patterns) for path in required), f"Required path outside {key}")
        api = set()
        for call in strings(row, "calls"):
            module, _, names = call.partition(":")
            require(
                all(k.isidentifier() for k in module.split(".")) and names.split(),
                f"Expected module:operations in {key}",
            )
            for operation in names.split():
                require(
                    operation.isidentifier()
                    and (not operation.startswith("_") or operation == "__version__"),
                    f"Private endpoint in {key}",
                )
                api.add(f"{module}.{operation}")
        return cls(
            key,
            row["purpose"],
            patterns,
            required,
            frozenset(api),
            strings(row, "external"),
            companions,
            review,
        )


@dataclass(frozen=True)
class Owner:
    role: Role
    bindings: tuple

    def companion(self, template):
        return template.format(**dict(self.bindings))


class Policy:
    def __init__(self, files):
        self.roles = {}
        self.grants = {}
        self.families = {}
        self.authority = {}
        self.patterns = []
        for source, body in sorted(files.items()):
            if not source.startswith(ROOT) or not source.endswith(".toml"):
                continue
            scope = PurePosixPath(source.removeprefix(ROOT)).parent
            data = tomllib.loads(body.decode("utf-8"))
            fields(data, (), ("role", "interface", "family", "authority"))
            for name, row in data.get("role", {}).items():
                require(name.isidentifier() and name not in self.roles, f"Duplicate role {name}")
                role = self.roles[name] = Role.read(name, row, scope)
                for pattern in role.shapes:
                    specificity = tuple(int(not VARIABLE.search(part)) for part in pattern.split("/"))
                    rank = (sum(specificity), specificity)
                    self.patterns.append((rank, shape(pattern), role))
            for key, row in data.get("interface", {}).items():
                require(key not in self.grants, f"Duplicate interface {key}")
                self.grants[key] = row
            for key, row in data.get("family", {}).items():
                require(key not in self.families, f"Duplicate family {key}")
                fields(
                    row,
                    ("collector", "variable", "pattern", "exports"),
                    ("factory", "default", "argument", "defaults", "arity", "record", "unique_value"),
                )
                require(
                    type(row["variable"]) is str
                    and row["variable"].isidentifier()
                    and strings(row, "exports"),
                    f"Invalid collector {key}",
                )
                require(
                    "*" in row["pattern"] and row["pattern"].endswith(".py") and ".." not in row["pattern"],
                    f"Invalid discovery shape {key}",
                )
                exports = set(row["exports"])
                require(all(name.isidentifier() for name in exports), f"Invalid export name {key}")
                for name, value in row.get("arity", {}).items():
                    require(
                        name in exports and type(value) is int and 0 <= value <= 64,
                        f"Invalid operation shape {key}",
                    )
                strings(row, "defaults")
                self.families[key] = row
            for name, row in data.get("authority", {}).items():
                path = qualify(scope, name)
                require(
                    path not in self.authority and path.endswith(".py") and "{" not in path,
                    f"Expected an authority file {name}",
                )
                fields(
                    row,
                    (),
                    (
                        "environment",
                        "arguments",
                        "loading",
                        "entry_points",
                        "process",
                        "network",
                        "options",
                        "dynamic_attributes",
                    ),
                )
                require(
                    all(
                        type(row[k]) is bool
                        for k in row
                        if k not in ("entry_points", "environment", "dynamic_attributes")
                    ),
                    f"Expected capability flags for {name}",
                )
                for field in ("entry_points", "environment", "dynamic_attributes"):
                    strings(row, field)
                self.authority[path] = row
        require(self.roles, "Missing architecture rules")
        interfaces.parse(self.grants)

    def lookup(self, path):
        found = []
        for rank, pattern, role in self.patterns:
            if match := pattern.fullmatch(path):
                found.append((rank, Owner(role, tuple(sorted(match.groupdict().items())))))
        if not found:
            return None
        score = max(rank for rank, _ in found)
        owners = [owner for rank, owner in found if rank == score]
        require(len(owners) == 1, f"Ambiguous role for {path}")
        return owners[0]

    def owner(self, path):
        owner = self.lookup(path)
        require(owner is not None, f"No declared owner for {path}")
        return owner

    def inventory(self, files):
        owners = {p: self.owner(p) for p in files}
        for role in self.roles.values():
            for path in role.required:
                require(
                    path in owners and owners[path].role == role,
                    f"Missing required {role.name} file {path}",
                )
        for path, owner in owners.items():
            for template in owner.role.companions:
                target = owner.companion(template)
                require(target in files, f"{path} requires {target}")
            if path.startswith("framework/") and path.endswith(".py"):
                parent = PurePosixPath(path).parent
                while parent != PurePosixPath("framework"):
                    init = (parent / "__init__.py").as_posix()
                    require(init in files, f"Missing package {init}")
                    parent = parent.parent
        for name in self.authority:
            require(any(matches(p, (name,)) for p in owners), f"Authority file is absent {name}")
        return owners
