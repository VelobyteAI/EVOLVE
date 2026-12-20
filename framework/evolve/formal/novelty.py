from collections import defaultdict

from ..admission import MAX_ADDITIONS, MAX_AUTO_BYTES, MAX_AUTO_RECORDS, MAX_TOTAL, cuts, shape, sizes
from ..library.data import MAX_BYTES, BudgetExceeded, identity, require
from ..library.relations import Classes
from .gains import _prior
from .ground import runs
from .refinement import Formula


def _separate(atoms, family, earlier, point):
    at = family.domain.bind(point)
    body = Formula(atoms)
    values = body.literal_row(at)
    body.domain(family.domain, values)
    target = {}
    for slot, expr in family.coordinates().items():
        value = expr.value(at)
        body.check(f"{body.term(expr, values)} == {body.number(value)}")
        target[slot] = value
    yield body, [], []

    def code(value):
        if type(value) is str:
            return atoms.setdefault(value, len(atoms) + 1)
        return int(value)

    fixed = []
    for prior in earlier:
        if not prior.needs <= family.needs:
            continue
        coords = prior.coordinates()
        require(coords.keys() == target.keys(), "Different implementation coordinates")
        if not prior.domain.parameters:
            fixed.append(tuple(code(coords[k].value({})) for k in target))
            continue
        env = {k: f"v{i}" for i, k in enumerate(prior.domain.parameters)}
        args = [(v, prior.domain.parameters[k].kind) for k, v in env.items()]
        f = Formula(atoms)
        f.domain(prior.domain, env, assume=True)
        differences = [f"{f.term(coords[k], env)} != {f.number(v)}" for k, v in target.items()]
        f.check(" || ".join(differences) or "false")
        default = prior.domain.bind()
        yield f, args, [f.number(default[k]) for k in env]

    wanted = tuple(map(code, target.values()))
    for start, step, length in runs(fixed):
        f = Formula(atoms)
        f.check(f"0 <= i && i < {f.number(length)}", assume=True)
        differences = []
        for base, delta, expected in zip(start, step, wanted, strict=True):
            candidate = f.let(f"{f.number(base)} + i * ({f.number(delta)})")
            differences.append(f"{candidate} != {f.number(expected)}")
        f.check(" || ".join(differences) or "false")
        yield f, [("i", int)], ["0i64"]


def _merges(catalog, selected, atoms):
    known = [x for x in catalog.relations.values() if x.kind == "equal" and x.id not in selected]
    extra = [x for x in catalog.relations.values() if x.kind == "equal" and x.id in selected]
    for edge in sorted(extra, key=lambda x: (len(x.when), x.id)):
        facts = edge.when | catalog.basis.environment(catalog.family(edge.left).needs)
        scope = sorted((x for x in known if x.when <= facts), key=lambda x: x.id)
        components = Classes(scope, facts)
        f = Formula(atoms)
        if len(scope) > 4096:
            raise BudgetExceeded("Too many native equality constraints")
        keys = {key for pair in (*scope, edge) for key in (pair.left, pair.right)}
        labels = {key: f.let(f.number(components.root(key))) for key in sorted(keys)}
        f.check(f"{labels[edge.left]} != {labels[edge.right]}")
        for pair in scope:
            f.check(f"{labels[pair.left]} == {labels[pair.right]}")
        yield f, [], []
        known.append(edge)


def _structure(catalog, key, gain, selected, atoms):
    f = Formula(atoms)
    family = catalog.family(key)
    if gain["kind"] == "component":
        parent = gain["used_by"]
        require(parent in selected, "Expected an admitted decomposition")
        user = catalog.family(parent)
        f.cover([key], user.dependencies)
        f.check(
            f"0 < {f.number(len(family.calls))} && {f.number(len(family.calls))} < {f.number(len(user.calls))}"
        )
    else:
        sources = sorted(gain["originals"])
        require(sources and not selected.intersection(sources), "Expected historical sources")
        for source in sources:
            link = catalog.presets[source]
            require(link.id in selected, "Specialization not in this contribution")
            f.check(f"{f.number(link.right)} == {f.number(key)}")
        if gain["kind"] == "combine":
            require(len(sources) >= 2, "Expected several historical families")
            f.check(f"{f.number(sources[0])} != {f.number(sources[-1])}")
        else:
            after = cuts(catalog, family)
            before = {v for s in sources for v in cuts(catalog, catalog.family(s))}
            for cut in gain["cuts"]:
                f.cover([cut], after)
                for old in sorted(before):
                    f.check(f"{f.number(cut)} != {f.number(old)}")
            f.check(f"0 < {f.number(len(gain['cuts']))}")
    yield f, [], []


def _checks(catalog, selected, gains, atoms):
    f = Formula(atoms)
    batch = sizes(catalog, sorted(selected))
    f.check(f"0 < {len(batch)}i64 && {len(batch)}i64 <= {MAX_ADDITIONS}i64")
    for size in batch:
        f.check(f"0 < {size}i64 && {size}i64 <= {MAX_BYTES}i64")
    f.check(" + ".join(map(f.number, batch)) + f" <= {MAX_TOTAL}i64")
    f.check(f"{len(catalog.objects)}i64 <= {MAX_AUTO_RECORDS}i64")
    f.check(f"{sum(sizes(catalog, catalog.objects))}i64 <= {MAX_AUTO_BYTES}i64")
    yield f, [], []
    yield from _merges(catalog, selected, atoms)
    old = defaultdict(list)
    for family in _prior(catalog, selected):
        old[shape(family)].append(family)
    for key in sorted(selected & catalog.families.keys()):
        family = catalog.family(key)
        gain = gains[key]
        prior = old[shape(family)]
        if gain["kind"] in ("component", "combine", "decomposition"):
            yield from _structure(catalog, key, gain, selected, atoms)
        if gain["kind"] not in ("combine", "decomposition"):
            trial = catalog.get(key).get("trial")
            point = trial["parameters"] if trial else {}
            yield from _separate(atoms, family, prior, point)
        prior.append(family)


def append(catalog, keys, admission, atoms, code, entry):
    selected = set(keys)
    previous, gains = admission["previous"], admission["gains"]
    require(0 < len(selected) <= MAX_ADDITIONS and selected == gains.keys(), "Wrong native gain scope")
    require(
        identity([catalog.basis.id, sorted(catalog.objects.keys() - selected)]) == previous,
        "Wrong prior library",
    )
    marker = identity([catalog.id, admission])[7:]
    remaining = 256 * 1024
    for count, (f, args, values) in enumerate(_checks(catalog, selected, gains, atoms)):
        name = f"gain_{count}_{marker[:16]}"
        function = f.body(name, args)
        call = f"if !{name}({', '.join(values)}) {{ return 1; }}"
        remaining -= len(function) + len(call)
        if remaining < 0:
            raise BudgetExceeded("Native gain proof input exceeded budget")
        entry.append(call)
        code.append(function)
