"""Inspect applicable and pending alternatives and sample their joint domains."""

import json
from itertools import islice

from ..library import PIPELINE
from ..library.data import integer
from ..library.native import trie


def add_commands(cmds):
    p = cmds.add_parser("match", help="look up applicable alternatives at a boundary")
    p.add_argument("program", nargs="*", default=list(PIPELINE))
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--pending", action="store_true", help="also list alternatives with missing guarantees")
    p.add_argument("--fact", action="append", default=[])
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--native", help="operator-built Rust index library")
    p.set_defaults(callback=match)
    p = cmds.add_parser("equivalents", help="traverse the checked class of an exact binding")
    p.add_argument("entry")
    p.add_argument("--parameters", type=json.loads, default={})
    p.add_argument("--fact", action="append", default=[])
    p.add_argument("--historical", action="store_true", help="include retired presets")
    p.add_argument("--budget", type=int, default=4096)
    p.set_defaults(callback=equivalents)
    p = cmds.add_parser("search", help="select complete compositions")
    p.add_argument("--fact", action="append", default=[])
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--egglog", action="store_true", help="minimize number of placements")
    p.add_argument("--budget", type=int, default=4096)
    p.add_argument("--native")
    p.set_defaults(callback=plans)
    p = cmds.add_parser("refine", help="enumerate new choices from an old hash")
    p.add_argument("entry")
    p.add_argument("--parameters", type=json.loads, default={})
    p.add_argument("--lock", action="append", default=[], metavar="POSITION.ARGUMENT")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(callback=refine)


def match(args, catalog):
    search = catalog.search(native=trie(args.native) if args.native else None)
    return [
        o.describe()
        for o in search.match(
            args.program, start=args.start, facts=args.fact, pending=args.pending, limit=args.limit
        )
    ]


def equivalents(args, catalog):
    return [
        dict(member.describe(), name=catalog.family(member.choice.entry).name)
        for member in catalog.search().equivalents(
            args.entry, args.parameters, facts=args.fact, historical=args.historical, budget=args.budget
        )
    ]


def plans(args, catalog):
    search = catalog.search(native=trie(args.native) if args.native else None)
    if args.egglog:
        from ..library.egg import cheapest

        cost, plan = cheapest(search, PIPELINE, lambda *_: 1, context=args.fact, budget=args.budget)
        return dict(cost=cost, plan=plan.describe())
    return [
        plan.describe()
        for plan in search.paths(PIPELINE, context=args.fact, limit=args.limit, budget=args.budget)
    ]


def refine(args, catalog):
    locks = []
    for field in args.lock:
        pos, arg = field.split(".", 1)
        locks.append((int(pos), arg))
    domain = catalog.search().refine(args.entry, args.parameters, locks=locks)
    return dict(
        start=domain.bind(),
        domain=domain.describe(),
        samples=list(islice(domain.points(), integer(args.limit, minimum=1, maximum=10000))),
    )
