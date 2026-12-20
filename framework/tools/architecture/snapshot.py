import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from evolve.gate import git, tree_id
from evolve.library.data import MAX_BYTES, require

FILE_LIMIT = 1 << 20
TOTAL_LIMIT = 256 << 20


def validate(path, mode):
    parts = PurePosixPath(path).parts
    require(
        parts
        and "/".join(parts) == path
        and all(
            re.fullmatch(r"[A-Za-z0-9_.-]+", part) and part not in ("..", ".", ".git") for part in parts
        ),
        f"Unsupported repository path {path!r}",
    )
    required = "100755" if path == ".githooks/pre-commit" else "100644"
    require(mode == required, f"{path} must be a regular file with Git mode {required}")


def budget(name, size, total):
    limit = MAX_BYTES if name.startswith("library/") else FILE_LIMIT
    require(0 <= size <= limit, f"{name} exceeds its file budget")
    require(total + size <= TOTAL_LIMIT, "Tree exceeds the architecture review budget")
    return total + size


@dataclass(frozen=True)
class Snapshot:
    label: str
    files: dict[str, bytes]


def paths():
    raw = git(".", "ls-files", "-z", "--others", "--cached", "--exclude-standard")
    for name in sorted(set(raw.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        if path.exists() or path.is_symlink():
            yield path


def working(entries=None):
    files, total = {}, 0
    for path in paths() if entries is None else entries:
        path = Path(path)
        name = path.as_posix()
        require(not any(p.is_symlink() for p in path.parents), f"Symlink in {name}")
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode), f"Expected regular file {name}")
        validate(name, "100755" if info.st_mode & 0o111 else "100644")
        total = budget(name, info.st_size, total)
        with path.open("rb") as stream:
            value = stream.read(info.st_size + 1)
        require(len(value) == info.st_size and name not in files, f"Concurrent or duplicate source {name}")
        files[name] = value
    return Snapshot("working", files)


def _records(label):
    listing = (
        git(".", "ls-files", "-s", "-z") if label == "index" else git(".", "ls-tree", "-r", "-z", label)
    )
    for record in listing.split(b"\0"):
        if not record:
            continue
        raw, path = record.split(b"\t", 1)
        if label == "index":
            mode, key, stage = raw.split()
            require(stage == b"0", "Unresolved index")
        else:
            mode, kind, key = raw.split()
            require(kind == b"blob", "Unexpected Git object")
        name = path.decode("ascii")
        validate(name, mode.decode("ascii"))
        yield name, key


def objects(label):
    if label != "index":
        label = tree_id(".", label)
    rows = list(_records(label))
    total, files = 0, {}
    for start in range(0, len(rows), 512):
        chunk = rows[start : start + 512]
        query = b"".join(key + b"\n" for _, key in chunk)
        lines = git(".", "cat-file", "--batch-check", input=query).splitlines()
        for (name, key), info in zip(chunk, lines, strict=True):
            oid, kind, size = info.split()
            require(oid == key and kind == b"blob", f"Missing file {name}")
            total = budget(name, int(size), total)
        response = git(".", "cat-file", "--batch", input=query)
        offset = 0
        for (name, _), line in zip(chunk, lines, strict=True):
            stop = response.index(b"\n", offset)
            require(name not in files and response[offset:stop] == line, f"Unexpected blob {name}")
            end = stop + 1 + int(line.split()[-1])
            require(response[end : end + 1] == b"\n", f"Truncated blob {name}")
            files[name] = response[stop + 1 : end]
            offset = end + 1
        require(offset == len(response), "Unconsumed Git objects")
    return Snapshot(label, files)


def snapshot(args):
    if args.tree:
        return objects(args.tree)
    if args.staged:
        return objects("index")
    return working()
