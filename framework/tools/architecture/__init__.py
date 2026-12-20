import ast
from functools import lru_cache
from pathlib import Path

from evolve.library.data import Invalid

from . import audit
from .policy import Policy


@lru_cache(maxsize=1)
def _sources():
    root = Path(__file__).resolve().parents[3]
    files = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for folder in ("framework/evolve", "framework/tools/architecture/rules")
        for p in (root / folder).rglob("*")
        if p.suffix in (".py", ".toml") and p.is_file()
    }
    policy = Policy(files)
    trees = {p: ast.parse(body, filename=p) for p, body in files.items() if p.endswith(".py")}
    owners = {p: policy.owner(p) for p in files}
    return policy, files, trees, owners


def architecture(path, source):
    name = Path(path).as_posix()
    data = source.encode() if isinstance(source, str) else source
    try:
        policy, files, trees, owners = _sources()
        owner = policy.owner(name)
        audit.source(name, data)
        if name.startswith("framework/evolve/") and name.endswith(".py"):
            audit.verify(
                policy,
                {**files, name: data},
                {**owners, name: owner},
                {**trees, name: ast.parse(data, filename=name)},
                {name},
            )
    except (ValueError, KeyError, ImportError, OSError, SyntaxError, TypeError) as error:
        raise Invalid(f"{name} {error}") from error
