from pathlib import Path

from ..formal.check import check
from ..library import Catalog, Store, identity
from ..library.data import parse, require
from ..library.manifest import package_bytes, read_package


def add_commands(cmds):
    p = cmds.add_parser("check", help="check the catalogue, optionally including new files")
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument(
        "--formal", action="store_true", help="check the generated Rattle, AnTT and Lean obligations"
    )
    p.add_argument(
        "--admission", action="store_true", help="compare a batch of additions with this snapshot"
    )
    p.add_argument(
        "--proof-out",
        type=Path,
        help="verify and retain the exact proof sources and receipt in a new directory",
    )
    p.add_argument("--reference-test", action="store_true", help="exercise bindings with a fixed CPU test")
    p.set_defaults(callback=validate)
    p = cmds.add_parser("package", help="validate and name a new package by its immutable content")
    p.add_argument("file", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(callback=package)
    p = cmds.add_parser("publish", help="atomically extend a local --store at the expected revision")
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--base", required=True)
    p.add_argument("--bootstrap", action="store_true", help="include bundled contributions")
    p.set_defaults(callback=publish)
    p = cmds.add_parser("contribute", help="verify a contribution and submit it if sharing is enabled")
    p.add_argument("files", nargs="+", type=Path)
    p.set_defaults(callback=contribute)


def validate(args, catalog):
    result = catalog.extend(
        records(args.files) if args.admission else [read_package(p) for p in args.files]
    )
    summary = dict(
        snapshot=result.id,
        records=len(result.objects),
        families=len(result.families),
        relations=len(result.relations),
        formal=None,
    )
    if args.admission:
        from ..admission import Review, assess

        try:
            summary["gains"] = assess(catalog, result)
        except Review as exc:
            raise ValueError(f"Requires review: {exc}") from exc
    if args.formal or args.proof_out:
        keys = summary["gains"].keys() if args.admission else None
        admission = (catalog.id, summary["gains"]) if args.admission else None
        options = dict(keys=keys, output=args.proof_out, admission=admission)
        if args.reference_test:
            from ..probe import verified

            summary["formal"], summary["reference"] = verified(result, **options)
        else:
            summary["formal"] = check(result, machine=True, **options)
    elif args.reference_test:
        from ..probe import exercise

        keys = summary["gains"].keys() if args.admission else result.objects.keys()
        summary["reference"] = exercise(result, keys)
    return summary


def source_lines(record):
    steps = record.get("plan")
    if type(steps) is not list:
        return
    for step in steps:
        if type(step) is not dict or type(step.get("rattle")) is not dict:
            continue
        root = step["rattle"]
        extra = root.get("functions", [])
        if type(extra) is not list:
            continue
        for function in (root, *extra):
            if type(function) is not dict:
                continue
            for key in ("body", "ensures", "proof"):
                lines = function.get(key)
                if type(lines) is list and all(type(s) is str for s in lines):
                    function[key] = [s.strip(" ") for s in lines]


def package(args, catalog):
    with args.file.open("rb") as f:
        raw = parse(f.read(65537))
    source_lines(raw)
    candidate = catalog.extend([raw])
    key = identity(raw)
    path = args.out / (key[7:] + ".json")
    args.out.mkdir(parents=True, exist_ok=True)
    payload = package_bytes(raw)
    with path.open("xb") as f:
        f.write(payload)
    return dict(id=key, path=str(path), snapshot=candidate.id, published=False)


def records(paths):
    from ..admission import MAX_ADDITIONS, MAX_TOTAL

    require(0 < len(paths) <= MAX_ADDITIONS, "Empty or oversized batch")
    require(sum(path.lstat().st_size for path in paths) <= MAX_TOTAL, "Oversized contribution")
    return [read_package(p) for p in paths]


def _admit(args, catalog, *, commit):
    from ..admission import Review, assess
    from ..participation.outbox import share
    from ..probe import verified

    additions = records(args.files)
    updated = catalog.extend(additions)
    try:
        gains = assess(catalog, updated)
    except Review as exc:
        raise ValueError(f"Requires review: {exc}") from exc
    evidence, executed = verified(updated, keys=gains, admission=(catalog.id, gains))
    if commit:
        saved = Store(args.store).publish(additions, expected=catalog.id, previous=catalog)
        require(saved.id == updated.id, "Unexpected publication identity")

    def submission():
        return dict(base=catalog.id, records=[updated.get(key) for key in sorted(gains)])

    return dict(
        snapshot=updated.id,
        published=commit,
        formal=evidence,
        reference=executed,
        sharing=share("contribution", submission),
    )


def contribute(args, catalog):
    return _admit(args, catalog, commit=False)


def publish(args, catalog):
    require(args.store is not None, "Select a local catalogue with --store")
    require(args.base == catalog.id, "Stale snapshot")
    if args.bootstrap:
        require(
            not args.files and not catalog.objects,
            "Bootstrap only installs bundled records into an empty store",
        )
        bundled = Catalog.bundled()
        evidence = check(bundled, machine=True)
        saved = Store(args.store).publish(bundled.objects.values(), expected=catalog.id)
        require(saved.id == bundled.id, "Unexpected publication identity")
        return dict(snapshot=saved.id, published=True, formal=evidence, sharing=None)
    return _admit(args, catalog, commit=True)
