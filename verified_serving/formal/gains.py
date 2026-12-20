"""Generate evidence of constructive gains against the prior snapshot.

Scope and opcode bucketing are part of the trusted translation. The proof
checker decides the actual arithmetic, cuts, and separation of graph classes.
"""

from pathlib import Path

from ..admission import _cuts, _shape
from ..library.data import MAX_BYTES, BudgetExceeded, identity, require
from ..library.manifest import package_bytes
from ..library.relations import Classes
from . import emit, ground


def _id(key):
    return int(key[7:], 16)


def _prior(catalog, selected):
    for key in sorted(catalog.families):
        family = catalog.families[key]
        if key in selected:
            continue
        edge = catalog.presets.get(key)
        if not edge or edge.id in selected:
            yield family


def _point(family, old, point):
    """Show legal inputs, actual output coordinates and novelty in this scope."""
    values = family.domain.bind(point)
    env = {k: f"({emit.number(v)} : Int)" for k, v in values.items()}
    target = {}
    witness = list(emit.conditions(family.domain, env))
    for slot, term in family.coordinates().items():
        value = emit.number(term.value(values))
        target[slot] = value
        witness.append(f"({emit.render(term, env)} = {value})")
    goal = " ∧ ".join([*witness, "True"])
    yield f"theorem point_{family.id[7:]} : {goal} := by decide\n"

    fixed = []
    for previous in old.get(_shape(family), []):
        if not previous.needs <= family.needs:
            continue
        coordinates = previous.coordinates()
        if not previous.domain.parameters and all(term.op == "literal" for term in coordinates.values()):
            fixed.append(tuple(int(emit.number(coordinates[k].args[0])) for k in target))
            continue
        source = emit._env(previous.domain)
        assumptions = list(emit.conditions(previous.domain, source))
        for slot, term in coordinates.items():
            assumptions.append(f"({emit.render(term, source)} = {target[slot]})")
        label = f"fresh_{family.id[7:]}_{previous.id[7:]}"
        yield emit._goal(label, source, assumptions, "False")
    yield from ground.separate(family.id, tuple(target.values()), fixed)


def _cuts_or_merge(catalog, family, gain):
    origins = gain["originals"]
    if gain["kind"] == "combine":
        actual = sorted(_id(k) for k in origins if catalog.presets[k].right == family.id)
        yield f"theorem joined_{family.id[7:]} : 2 ≤ ({actual} : List Nat).eraseDups.length := by decide\n"
    else:
        after = sorted(_cuts(catalog, family))
        before = sorted({i for key in origins for i in _cuts(catalog, catalog.family(key))})
        cut = gain["cuts"][0]
        yield (
            f"theorem decomposed_{family.id[7:]} : {cut} ∈ ({after} : List Nat) ∧ "
            f"{cut} ∉ ({before} : List Nat) := by decide\n"
        )


def _equalities(catalog, selected):
    known = [
        edge for key, edge in catalog.relations.items() if edge.kind == "equal" and key not in selected
    ]
    extra = [
        catalog.relations[k]
        for k in selected
        if k in catalog.relations and catalog.relations[k].kind == "equal"
    ]
    for edge in sorted(extra, key=lambda e: (len(e.when), e.id)):
        facts = edge.when | (catalog.family(edge.left).needs & catalog.basis.ambient)
        scope = [e for e in known if e.when <= facts]
        classes = Classes(scope, facts)
        left = classes.root(edge.left)
        members = {edge.left}
        pairs = []
        for e in scope:
            pairs.append((_id(e.left), _id(e.right)))
            if classes.root(e.left) == left:
                members.update((e.left, e.right))
        side = sorted(map(_id, members))
        yield (
            f"theorem merge_{edge.id[7:]} : ¬ Admission.Related {sorted(pairs)} {_id(edge.left)} {_id(edge.right)} :=\n"
            f"  Admission.separate {side} (by decide) (by decide)\n"
        )
        known.append(edge)


def _goals(catalog, selected, gains):
    from ..admission import MAX_ADDITIONS, MAX_AUTO_BYTES, MAX_AUTO_RECORDS, MAX_TOTAL

    sizes = [len(package_bytes(catalog.get(key))) for key in sorted(selected)]
    yield f"theorem batch : Admission.fits {MAX_ADDITIONS} {MAX_BYTES} {MAX_TOTAL} {sizes} = true := by decide\n"
    prior = [len(body) for key, body in catalog.objects.items() if key not in selected]
    batch = [len(catalog.objects[key]) for key in sorted(selected)]
    yield (
        f"theorem capacity : {len(prior)} + ({batch} : List Nat).length ≤ {MAX_AUTO_RECORDS} ∧ "
        f"{sum(prior)} + ({batch} : List Nat).sum ≤ {MAX_AUTO_BYTES} := by decide\n"
    )
    yield from _equalities(catalog, selected)
    old = {}
    for family in _prior(catalog, selected):
        old.setdefault(_shape(family), []).append(family)
    for key in sorted(selected & catalog.families.keys()):
        family, gain = catalog.family(key), gains[key]
        kind = gain["kind"]
        if kind in ("combine", "decomposition"):
            yield from _cuts_or_merge(catalog, family, gain)
        else:
            if kind == "component":
                user = catalog.family(gain["used_by"])
                members = sorted(map(_id, user.dependencies))
                yield f"theorem used_{key[7:]} : {_id(key)} ∈ ({members} : List Nat) := by decide\n"
            trial = catalog.get(key).get("trial")
            yield from _point(family, old, trial["parameters"] if trial else {})
        old.setdefault(_shape(family), []).append(family)


def script(catalog, keys, previous, gains, *, budget=2_000_000):
    selected = set(keys)
    require(selected and selected == gains.keys(), "Wrong gain evidence scope")
    require(
        identity([catalog.basis.id, sorted(catalog.objects.keys() - selected)]) == previous,
        "Cannot apply admission evidence to another base",
    )
    code = [
        Path(__file__).with_name("Admission.lean").read_text(),
        f"namespace Gain_{previous[7:]}_{catalog.id[7:]}",
    ]
    count = 0
    for statement in _goals(catalog, selected, gains):
        budget -= len(statement.encode())
        if budget < 0:
            raise BudgetExceeded("Gain proof input exceeded budget")
        code.append(statement)
        count += 1
    code.append(f"end Gain_{previous[7:]}_{catalog.id[7:]}\n")
    return "\n".join(code), count
