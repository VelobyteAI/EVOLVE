"""Pointwise classes retain historical presets without merging entire supersets."""

from collections import defaultdict, deque
from dataclasses import dataclass

from .data import BudgetExceeded, frozen, integer, require
from .domain import translate
from .index import Choice


@dataclass(frozen=True, slots=True)
class Member:
    choice: Choice
    proofs: tuple[str, ...]
    historical: bool
    parent: Choice | None = None

    def describe(self):
        return dict(**self.choice.describe(), proofs=list(self.proofs), historical=self.historical)


def adjacency(catalog):
    rows = defaultdict(list)
    for key in sorted(catalog.relations):
        edge = catalog.relations[key]
        rows[edge.left].append(edge)
        rows[edge.right].append(edge)
    return dict(rows)


def component(search, entry, parameters=None, *, facts=(), historical=False, budget=4096, charge=None):
    """Visit each proved equal binding once, including exact preimages of specialization maps.

    A specialization gives an equality *at the image point*. Inverting it
    can be expensive. Exploration that reaches the work limit raises an
    explicit error and never implies that the current component is complete.
    """
    integer(budget, minimum=1, maximum=1_000_000)
    catalog = search.catalog
    facts = frozenset(facts)
    catalog.basis.check_facts(facts)
    initial = catalog.family(entry)
    require(initial.needs <= facts, f"Missing guarantees for {initial.name}")
    queue = deque()
    seen = set()

    def spend():
        nonlocal budget
        if budget == 0:
            raise BudgetExceeded("Equivalence traversal exhausted its budget")
        budget -= 1
        if charge is not None:
            charge()

    def offer(family, values, path, parent=None):
        if not family.needs <= facts:
            return
        point = family.domain.bind(values)
        marker = family.id, tuple(point.items())
        if marker not in seen:
            spend()
            seen.add(marker)
            queue.append((family, point, path, parent))

    offer(initial, parameters, ())
    while queue:
        family, point, path, parent = queue.popleft()
        current = Choice(family.id, frozen(point), catalog.id)
        hidden = family.id in catalog.presets
        if historical or not hidden:
            yield Member(current, path, hidden, parent)
        for edge in search.adjacent.get(family.id, ()):
            spend()
            if not edge.when <= facts:
                continue
            dest = catalog.family(edge.right if family.id == edge.left else edge.left)
            if not dest.needs <= facts:
                continue
            proof = (*path, edge.id)
            if edge.kind == "equal":
                offer(dest, point, proof, current)
            elif family.id == edge.left:
                offer(dest, translate(edge.mapping, point), proof, current)
            else:
                equations = [(term, point[k]) for k, term in edge.mapping.items()]
                for values in dest.domain.points(equations=equations, budget=max(1, budget), charge=spend):
                    spend()
                    offer(dest, values, proof, current)
