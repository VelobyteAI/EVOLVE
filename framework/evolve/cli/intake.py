import json
import sys
from pathlib import Path

from ..admission import MAX_ADDITIONS, MAX_TOTAL, Review, assess
from ..library.data import _pairs, fields, identity, parse, reference, require
from ..library.manifest import package_bytes


def add_commands(cmds):
    p = cmds.add_parser("intake", help="apply contribution preflight to a JSON batch on standard input")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--terms", required=True)
    p.set_defaults(callback=prepare)


def prepare(args, catalog):
    from .community import LIMIT, VERSION

    require(args.terms == VERSION, "Sharing terms changed")
    raw = sys.stdin.buffer.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "Submission too large")
    batch = fields(json.loads(raw, object_pairs_hook=_pairs), ("base", "records"))
    proposed = reference(batch["base"])
    records = batch["records"]
    require(type(records) is list and 0 < len(records) <= MAX_ADDITIONS, "Invalid batch")
    checked = [parse(package_bytes(value)) for value in records]
    require(sum(len(package_bytes(x)) for x in checked) <= MAX_TOTAL, "Oversized contribution")
    table = {identity(value): value for value in checked}
    require(len(table) == len(checked), "Duplicate contributions")
    incoming = sorted(table.keys() - catalog.objects.keys())
    result = dict(previous=catalog.id, proposed=proposed)
    if not incoming:
        return dict(**result, decision="duplicate")
    candidate = catalog.extend(table[k] for k in incoming)
    try:
        gains = assess(catalog, candidate)
    except Review as exc:
        raise ValueError(f"Requires review: {exc}") from exc
    args.out.mkdir(mode=0o700)
    for key in incoming:
        with (args.out / (key[7:] + ".json")).open("xb") as f:
            f.write(package_bytes(table[key]))
    return dict(**result, decision="proof-required", snapshot=candidate.id, records=len(gains))
