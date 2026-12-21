from collections.abc import Mapping
from dataclasses import dataclass

from . import checks
from .construction import Family, bindings
from .data import canonical, fields, frozen, names, reference, require
from .domain import translate
from .expr import Expr


@dataclass(frozen=True, slots=True)
class Relation:
    id: str
    kind: str
    left: str
    right: str
    mapping: Mapping[str, Expr]
    when: frozenset[str]


@dataclass(frozen=True, slots=True)
class Resolution:
    original: Family
    old_values: Mapping
    family: Family
    values: Mapping
    chain: tuple[Relation, ...]

    def describe(self):
        return dict(
            requested=self.original.id,
            parameters=dict(self.old_values),
            active=self.family.id,
            name=self.family.name,
            resolved=dict(self.values),
            proofs=[step.id for step in self.chain],
        )


def read_relation(key, raw, basis, families, *, adapters=None):
    left, right = reference(raw.get("left")), reference(raw.get("right"))
    require(left != right and left in families and right in families, "Expected two distinct constructions")
    a, b = families[left], families[right]
    require(a.pattern == b.pattern, "Incompatible source regions")
    require(
        all(
            x.algorithm == y.algorithm and x.args.keys() == y.args.keys()
            for x, y in zip(a.calls, b.calls, strict=True)
        ),
        "A different program needs its own implementation proof",
    )
    active_basis = basis
    if a.program or b.program:
        require(
            a.program
            and b.program
            and a.program.fingerprint == b.program.fingerprint
            and tuple(a.domain.parameters) == tuple(b.domain.parameters),
            "Different program realization",
        )
        if a.program.contract != basis.id:
            require(adapters and a.program.contract in adapters, "Unknown capability contract")
            active_basis = adapters[a.program.contract]
    kind = raw["kind"]
    required = ("kind", "left", "right")
    if kind == "specialize":
        fields(raw, (*required, "map"))
        require(
            b.needs <= a.needs and b.emits >= a.emits, "Replacement loses guarantees or needs more facts"
        )
        mapping = bindings(a.domain, b.domain, raw["map"])
        require(
            [x.op for x in a.calls] == [x.op for x in b.calls], "Original realization must be recoverable"
        )
        coords = b.coordinates()
        checks.agree(a.domain, [(v, coords[pos].substitute(mapping)) for pos, v in a.coordinates().items()])
        return Relation(key, kind, left, right, mapping, frozenset())

    fields(raw, required, ("when",))
    require(kind == "equal", f"Unexpected relationship {kind!r}")
    guard = frozenset(names(raw.get("when", [])))
    require(guard == active_basis.environment(guard), "Unknown equality guard")
    active_basis.check_facts(guard | a.needs | b.needs)
    require(
        canonical(a.domain.describe()) == canonical(b.domain.describe())
        and a.emits == b.emits
        and a.needs | guard == b.needs | guard,
        "Equality requires identical domains, premises and guarantees in this context",
    )
    for x, y in zip(a.calls, b.calls, strict=True):
        require(x.op == y.op, "Equality requires a common primitive law")
        hidden = x.contract(active_basis).internal
        checks.agree(a.domain, [(v, y.args[k]) for k, v in x.args.items() if k not in hidden])
    return Relation(key, kind, left, right, frozen({}), guard)


def resolve(catalog, entry, point=None):
    family = original = catalog.family(entry)
    old_values = values = family.domain.bind(point)
    chain = []
    while family.id in catalog.presets:
        edge = catalog.presets[family.id]
        chain.append(edge)
        family = catalog.families[edge.right]
        values = family.domain.bind(translate(edge.mapping, values))
    return Resolution(original, frozen(old_values), family, frozen(values), tuple(chain))


class Classes:
    def __init__(self, edges=(), facts=frozenset()):
        self.parent = {}
        for edge in edges:
            if edge.kind == "equal" and edge.when <= facts:
                self.union(edge.left, edge.right)

    def root(self, node):
        path = []
        while node in self.parent:
            path.append(node)
            node = self.parent[node]
        for item in path:
            self.parent[item] = node
        return node

    def union(self, left, right):
        a, b = sorted((self.root(left), self.root(right)))
        if a == b:
            return False
        self.parent[b] = a
        return True
