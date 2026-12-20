import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from .admission import MAX_ADDITIONS, MAX_TOTAL, Review, assess, growth
from .formal.check import check
from .library import Catalog, Invalid
from .library.data import MAX_BYTES, canonical, digest, identity, parse, require
from .library.manifest import dependencies, package_bytes

LIBRARY = (b"library",)
REGULAR = (b"100644", b"blob")
MAX_TREE = 64 * 1024 * 1024


def checker_id():
    base = Path(__file__).resolve().parent
    paths = [p for pattern in ("*.py", "*.lean") for p in base.rglob(pattern)]
    return identity({f.relative_to(base).as_posix(): digest(f.read_bytes()) for f in paths})


def git(repo, *args, input=None):
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        input=input,
        capture_output=True,
        check=True,
        timeout=30,
    ).stdout


def tree_id(repo, ref):
    require(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", ref), "Use the exact base and candidate object IDs")
    return git(repo, "rev-parse", "--verify", ref + "^{tree}").decode("ascii").strip()


def tree(repo, oid):
    require(int(git(repo, "cat-file", "-s", oid)) <= MAX_TREE, "Git tree exceeds the review budget")
    entries = {}
    for record in git(repo, "ls-tree", "-z", oid).split(b"\x00"):
        if record:
            meta, path = record.split(b"\t", 1)
            mode, kind, key = meta.split()
            require(path not in entries, "Duplicate Git entry")
            entries[path] = (mode, kind, key)
    return entries


def additions(repo, before, after):
    for segment in LIBRARY:
        old, new = tree(repo, before), tree(repo, after)
        a, b = old.pop(segment, None), new.pop(segment, None)
        if old != new or not a or not b or a[:2] != (b"040000", b"tree") or b[:2] != a[:2]:
            raise Review("Change outside the submission directory")
        before, after = a[2], b[2]
    old, new = tree(repo, before), tree(repo, after)
    if any(new.get(p) != v for p, v in old.items()):
        raise Review("Change to immutable library history")
    delta = {p: v for p, v in new.items() if p not in old}
    require(0 < len(delta) <= MAX_ADDITIONS, "Empty or oversized batch")
    return old, delta


def read_records(repo, entries, *, limit=None, usage=None):
    keys = sorted(entries)
    for path in keys:
        require(
            entries[path][:2] == REGULAR and re.fullmatch(rb"[0-9a-f]{64}\.json", path),
            "Only regular, content-addressed JSON packages may be admitted",
        )
    if limit is None and len(keys) > 1024:
        for start in range(0, len(keys), 1024):
            yield from read_records(repo, {k: entries[k] for k in keys[start : start + 1024]}, usage=usage)
        return
    query = b"".join(entries[path][2] + b"\n" for path in keys)
    sizes = git(repo, "cat-file", "--batch-check=%(objectsize)", input=query).splitlines()
    lengths = [int(v) for v in sizes]
    require(len(keys) == len(lengths) and all(0 < n <= MAX_BYTES for n in lengths), "Invalid blob sizes")
    require(limit is None or sum(lengths) <= limit, "Package batch exceeds byte budget")
    if usage is not None:
        usage.update(growth(usage["records"], usage["bytes"] + sum(lengths)))
    data = git(repo, "cat-file", "--batch", input=query)
    offset = 0
    for path, size in zip(keys, lengths, strict=True):
        end = data.index(b"\n", offset)
        oid, kind, length = data[offset:end].split()
        require(oid == entries[path][2] and kind == b"blob" and int(length) == size, "Git object mismatch")
        body = data[end + 1 : end + 1 + size]
        raw = parse(body)
        require(body == package_bytes(raw), "Use the canonical package command for submissions")
        require(digest(canonical(raw))[7:].encode() + b".json" == path, "Package identity mismatch")
        offset = end + size + 2
        yield raw
    require(offset == len(data), "Unconsumed Git objects")


def classify(repo, base, candidate):
    before, after = tree_id(repo, base), tree_id(repo, candidate)
    old, delta = additions(repo, before, after)
    usage = growth(len(old) + len(delta), 0)
    additions_list = list(read_records(repo, delta, limit=MAX_TOTAL, usage=usage))
    for record in additions_list:
        for ref in dependencies(record):
            name = ref[7:].encode("ascii") + b".json"
            require(name in old or name in delta, "Missing dependency")
    catalog = Catalog.empty().extend(read_records(repo, old, usage=usage))
    updated = catalog.extend(additions_list)
    gains = assess(catalog, updated)
    return updated, dict(
        base=base,
        checker=checker_id(),
        base_tree=before,
        candidate=candidate,
        tree=after,
        previous=catalog.id,
        contribution_tree=usage,
        gains=gains,
        snapshot=updated.id,
        additions=sorted(updated.objects.keys() - catalog.objects.keys()),
    )


def preflight(repo, base, candidate):
    try:
        _, result = classify(repo, base, candidate)
    except Review as exc:
        raise Invalid(str(exc)) from exc
    return dict(decision="proof-required", **result)


def evaluate(repo, base, candidate, *, output=None, reference_test=False):
    try:
        catalog, result = classify(repo, base, candidate)
    except Review as exc:
        return dict(decision="framework-review", candidate=candidate, base=base, reason=str(exc))
    options = dict(
        keys=result["additions"],
        output=output,
        admission=(result["previous"], result["gains"]),
    )
    if reference_test:
        from .probe import verified

        evidence, result["reference"] = verified(catalog, **options)
    else:
        evidence = check(catalog, machine=True, **options)
    return dict(decision="library-pass", **result, evidence=evidence)


def main(argv=None):
    args = argparse.ArgumentParser(
        description="Evaluate an untrusted Git tree as data using a separately trusted installation."
    )
    args.add_argument("--repo", type=Path, default=Path.cwd())
    args.add_argument("--base", required=True)
    args.add_argument("--candidate", required=True)
    args.add_argument(
        "--reference-test", action="store_true", help="exercise additions with the CPU reference callable"
    )
    args.add_argument("--proof-out", type=Path, help="store generated evidence outside both Git trees")
    args.add_argument(
        "--preflight", action="store_true", help="only validate format, bounds and the proposed gain"
    )
    opt = args.parse_args(argv)
    if opt.preflight and (opt.reference_test or opt.proof_out):
        args.error("Preflight cannot produce proof or execution results")
    try:
        report = (
            preflight(opt.repo, opt.base, opt.candidate)
            if opt.preflight
            else evaluate(
                opt.repo, opt.base, opt.candidate, output=opt.proof_out, reference_test=opt.reference_test
            )
        )
    except (Invalid, OSError, ValueError, subprocess.SubprocessError) as e:
        print(json.dumps(dict(decision="refused", reason=str(e))), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["decision"] in ("library-pass", "proof-required") else 3


if __name__ == "__main__":
    raise SystemExit(main())
