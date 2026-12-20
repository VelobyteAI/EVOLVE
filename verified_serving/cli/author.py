"""Package untrusted declarations locally. Publication never requires uploading a workload."""

from pathlib import Path

from ..formal.check import check
from ..library import Catalog, Store, identity
from ..library.data import parse, require
from ..library.manifest import package_bytes, read_package


def add_commands(cmds):
    p = cmds.add_parser("check", help="check the catalogue, optionally including new files")
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument(
        "--formal", action="store_true", help="require pinned Lean and check all generated theorems"
    )
    p.add_argument(
        "--admission", action="store_true", help="compare a batch of additions with this snapshot"
    )
    p.add_argument(
        "--proof-out",
        type=Path,
        help="require Lean and keep the exact proof sources and receipt in a new directory",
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


def validate(args, catalog):
    result = catalog.extend([read_package(p) for p in args.files])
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
        summary["formal"] = check(result, keys=keys, output=args.proof_out, admission=admission)
    if args.reference_test:
        from ..probe import exercise

        keys = summary["gains"].keys() if args.admission else result.objects.keys()
        summary["reference"] = exercise(result, keys)
    return summary


def package(args, catalog):
    with args.file.open("rb") as f:
        raw = parse(f.read(65537))
    candidate = catalog.extend([raw])
    key = identity(raw)
    path = args.out / (key[7:] + ".json")
    args.out.mkdir(parents=True, exist_ok=True)
    payload = package_bytes(raw)
    with path.open("xb") as f:
        f.write(payload)
    return dict(id=key, path=str(path), snapshot=candidate.id, published=False)


def publish(args, catalog):
    require(args.store is not None, "Select a local catalogue with --store")
    require(args.base == catalog.id, "Stale snapshot")
    additions = list(Catalog.bundled().objects.values()) if args.bootstrap else []
    additions.extend(read_package(p) for p in args.files)
    candidate = catalog.extend(additions)
    evidence = check(candidate)
    committed = Store(args.store).publish(additions, expected=args.base)
    require(committed.id == candidate.id, "Unexpected publication identity")
    return dict(snapshot=committed.id, formal=evidence)
