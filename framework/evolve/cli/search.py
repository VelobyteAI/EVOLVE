import json
from itertools import islice

from ..library.data import fields, integer, require
from ..library.native import trie


def add_commands(cmds):
    p = cmds.add_parser("match", help="look up applicable alternatives at a boundary")
    p.add_argument("program", nargs="*", default=[])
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
    p.add_argument("program", nargs="*")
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
    p = cmds.add_parser("congruent", help="substitute checked equivalents inside a selected composition")
    p.add_argument("choices", type=json.loads)
    p.add_argument("--fact", action="append", default=[])
    p.add_argument("--incoming", action="append", default=[])
    p.add_argument("--lock", action="append", default=[], metavar="POSITION.ARGUMENT")
    p.add_argument("--egglog", action="store_true")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--budget", type=int, default=4096)
    p.set_defaults(callback=contextual)


def match(args, catalog):
    search = catalog.search(native=trie(args.native) if args.native else None)
    return [
        o.describe()
        for o in search.match(
            args.program or catalog.basis.entry,
            start=args.start,
            facts=args.fact,
            pending=args.pending,
            limit=args.limit,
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

        cost, plan = cheapest(
            search, args.program or catalog.basis.entry, lambda *_: 1, context=args.fact, budget=args.budget
        )
        return dict(cost=cost, plan=plan.describe())
    return [
        plan.describe()
        for plan in search.paths(
            args.program or catalog.basis.entry, context=args.fact, limit=args.limit, budget=args.budget
        )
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


def contextual(args, catalog):
    search = catalog.search()
    require(type(args.choices) is list and 0 < len(args.choices) <= 256, "Supply a list of choices")
    values = []
    pattern = []
    for row in args.choices:
        fields(row, ("entry",), ("parameters", "snapshot"))
        require(row.get("snapshot", catalog.id) == catalog.id, "Stale choice")
        values.append(search.choice(row["entry"], row.get("parameters")))
        pattern.extend(catalog.family(row["entry"]).pattern)
    seed = search.compose(pattern, values, context=args.fact, incoming=args.incoming)
    locks = []
    for slot in args.lock:
        i, k = slot.split(".", 1)
        locks.append((int(i), k))
    seed = seed.restrict(locks)
    options = dict(context=args.fact, incoming=args.incoming, budget=args.budget)
    if args.egglog:
        from ..library.egg import congruent

        chosen = congruent(search, seed, lambda p: len(p.choices), **options)
        return dict(plan=chosen.plan.describe(), cost=chosen.cost, considered=chosen.points)
    return [
        m.describe()
        for m in islice(search.congruent(seed, **options), integer(args.limit, minimum=1, maximum=10000))
    ]
