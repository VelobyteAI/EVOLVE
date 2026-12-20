import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from ..admission import MAX_AUTO_BYTES, MAX_AUTO_RECORDS
from .data import MAX_BYTES, canonical, digest, reference, require
from .store import header, write_atomic


def delta_header(before, after, basis):
    return canonical(dict(format=2, base=reference(before), snapshot=reference(after), basis=basis)) + b"\n"


def changes(previous, current, path):
    require(previous.basis.id == current.basis.id, "Changed operation definitions")
    require(previous.objects.keys() < current.objects.keys(), "Expected a strict extension")
    data = bytearray(delta_header(previous.id, current.id, current.basis.id))
    added = sorted(current.objects.keys() - previous.objects.keys())
    for key in added:
        data.extend(current.objects[key])
        data.extend(b"\n")
    write_atomic(path, data)
    return len(added)


class ExactLocation(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


@contextmanager
def stream(source):
    if "://" not in source:
        path = Path(source)
        require(path.is_file() and not path.is_symlink(), "Supply a regular library file")
        with path.open("rb") as f:
            yield f
        return
    parsed = urlsplit(source)
    require(
        parsed.scheme == "https"
        and parsed.hostname
        and parsed.username is None
        and not parsed.fragment
        and not parsed.query,
        "Supply a public HTTPS release URL without credentials",
    )
    request = urllib.request.Request(
        source, headers={"Accept": "application/octet-stream", "User-Agent": "EVOLVE"}
    )
    with urllib.request.build_opener(ExactLocation).open(request, timeout=20) as reply:
        require(reply.status == 200, "Expected a complete release")
        yield reply


def update(store, source, expected, *, base=None):
    reference(expected)
    current = store.load()
    require(base is None or current.id == reference(base), "Local catalogue changed")
    if current.id == expected:
        return dict(snapshot=expected, added=0)
    limit = time.monotonic() + 180
    with stream(source) as handle:
        intro = handle.readline(1025)
        partial = intro == delta_header(current.id, expected, current.basis.id)
        require(
            partial or intro == header(expected, current.basis.id),
            "Invalid release or wrong parent snapshot",
        )
        seen = set()
        additions = []
        total = sum(map(len, current.objects.values()))
        while line := handle.readline(MAX_BYTES + 2):
            require(time.monotonic() <= limit, "Library transfer timed out")
            require(len(line) <= MAX_BYTES + 1 and line.endswith(b"\n"), "Malformed library record")
            body = line[:-1]
            key = digest(body)
            require(key not in seen and len(seen) < MAX_AUTO_RECORDS, "Repeated record or oversize release")
            seen.add(key)
            if key in current.objects:
                require(not partial and body == current.objects[key], "Unexpected existing object")
                continue
            total += len(body)
            require(
                total <= MAX_AUTO_BYTES and len(current.objects) + len(additions) < MAX_AUTO_RECORDS,
                "Catalogue size exceeded",
            )
            additions.append(body)
    require(partial or current.objects.keys() <= seen, "Release would discard local history")
    candidate = current.extend(additions)
    require(candidate.id == expected, "Release digest mismatch")
    installed = store._commit(current, candidate)
    require(installed.id == expected, "Published snapshot mismatch")
    return dict(snapshot=expected, previous=current.id, added=len(additions))


def add_commands(cmds):
    p = cmds.add_parser("sync", help="import a pinned complete or incremental library into --store")
    p.add_argument("source", help="local export or operator-selected HTTPS URL")
    p.add_argument("--revision", required=True, help="trusted destination snapshot ID")
    p.add_argument("--base", help="require this current store revision")
    p.set_defaults(callback=synchronize)


def synchronize(args, _):
    from .store import Store

    require(args.store and not args.expected, "Use --store and --revision for sync")
    return update(Store(args.store), args.source, args.revision, base=args.base)
