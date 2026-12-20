import re
from collections.abc import Mapping
from functools import cache
from importlib import import_module
from pathlib import Path


class _Members(Mapping):
    def __init__(self, paths, entry):
        self._paths = paths
        self._entry = entry
        self._load = cache(self._resolve)

    def __iter__(self):
        return iter(self._paths)

    def __len__(self):
        return len(self._paths)

    def __contains__(self, key):
        return key in self._paths

    def __getitem__(self, key):
        return self._load(key)

    def _resolve(self, key):
        module = import_module(self._paths[key][0])
        if isinstance(self._entry, str):
            return getattr(module, self._entry)
        for symbol in self._entry:
            if not hasattr(module, symbol):
                raise TypeError(f"{module.__name__} lacks {symbol}")
        return module

    def directory(self, key):
        return self._paths[key][1]

    def factory(self, key, *args, **kwargs):
        return self[key](*args, **kwargs)


def _wildcards(shape, relative):
    if not shape:
        return None if relative else []
    head, rest = shape[0], shape[1:]
    if head == "**":
        for depth in range(len(relative) - len(rest) + 1):
            found = _wildcards(rest, relative[depth:])
            if found is not None:
                return [*relative[:depth], *found]
        return None
    if not relative or head not in ("*", relative[0]):
        return None
    found = _wildcards(rest, relative[1:])
    return None if found is None else [relative[0], *found] if head == "*" else found


def members(file, package, pattern, entry):
    root = Path(file).parent
    parts = Path(pattern).parts
    if (
        not package
        or not set(parts).intersection({"*", "*.py", "**"})
        or not pattern.endswith(".py")
        or Path(pattern).is_absolute()
        or any(part not in ("*", "**") and not part.isidentifier() for part in parts[:-1])
        or parts.count("**") > 1
        or (parts[-1] != "*.py" and not Path(pattern).stem.isidentifier())
    ):
        raise ValueError(f"Expected a bounded family pattern in {package}: {pattern}")
    shape = Path(pattern).with_suffix("").parts
    paths = {}
    seen = set()
    for path in sorted(root.glob(pattern)):
        if not path.is_file() or path == Path(file) or (path.name == "__init__.py" and parts[-1] == "*.py"):
            continue
        relative = path.relative_to(root).with_suffix("").parts
        if not all(part.isidentifier() and part != "__pycache__" for part in relative):
            continue
        if (
            any((root.joinpath(*relative[:i])).is_symlink() for i in range(1, len(relative)))
            or path.is_symlink()
        ):
            raise ValueError(f"Family entry must be local to {package}: {path}")
        module = relative[:-1] if relative[-1] == "__init__" else relative
        fields = _wildcards(shape, relative)
        key = fields[-1] if entry else ".".join(fields)
        name = re.sub("[^a-z0-9]", "", key.lower()) if entry else key
        if not name or name in seen:
            raise ValueError(f"Duplicate member {key} in {package}")
        seen.add(name)
        paths[key] = ".".join((package, *module)), path.parent
    return _Members(paths, entry)
