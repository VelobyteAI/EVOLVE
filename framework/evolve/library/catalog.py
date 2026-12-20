import json
from collections.abc import Mapping
from dataclasses import dataclass

from .construction import Family, read_family
from .data import canonical, frozen, identity, integer, reference, require, symbol
from .kernel import Basis
from .manifest import directory, ordered
from .relations import Classes, Relation, read_relation, resolve
from .sequence import serving


def _trial(family, raw, families, basis):
    baseline = families[raw["baseline"]]
    require(family.pattern == baseline.pattern, "Trial changes the workload region")
    require(
        raw["objective"] in ("latency", "throughput", "memory", "transfers", "prompt_steps", "adaptive"),
        "Unknown objective",
    )
    require(
        type(raw["parameters"]) is dict and type(raw["baseline_parameters"]) is dict,
        "Expected parameter objects",
    )
    workload = raw["workload"]
    require(isinstance(workload, dict) and 0 < len(workload) <= 32, "Supply a workload witness")
    if raw["objective"] != "adaptive":
        for field, value in workload.items():
            symbol(field)
            integer(value, minimum=1)
    a = baseline.bind(raw["baseline_parameters"])
    b = family.bind(raw["parameters"])
    require(a != b, "Trial does not change the realization")
    if raw["objective"] == "adaptive":
        from ..formal.program import examples

        require(
            len(baseline.calls) == 1 and baseline.calls[0].decision and baseline.calls[0].algorithm is None,
            "Expected a static grant baseline",
        )
        require(
            a[0]["op"] == b[0]["op"]
            and a[0]["args"] == {k: v for k, v in b[0]["args"].items() if not k.startswith("@")},
            "Compare the identical base controls",
        )
        examples(family, raw)
    if raw["objective"] == "prompt_steps":
        require(
            all(call.algorithm is None for item in (family, baseline) for call in item.calls),
            "Static resource law requires a fixed grant",
        )
        from .resource import validate

        require(basis.id == serving().id, "Resource law requires the stock basis")
        validate(a, b, workload)


def _relations(edges):
    presets = {}
    pairs = set()
    for edge in edges.values():
        if edge.kind == "specialize":
            require(edge.left not in presets, "Conflicting preset")
            presets[edge.left] = edge
        else:
            pair = (frozenset((edge.left, edge.right)), edge.when)
            require(pair not in pairs, "Duplicate equality in the same context")
            pairs.add(pair)
    for source in presets:
        seen = set()
        while source in presets:
            require(source not in seen, "Cyclic preset resolution")
            seen.add(source)
            require(len(seen) <= 128, "Excessive preset chain")
            source = presets[source].right
    return frozen(presets)


@dataclass(frozen=True, slots=True)
class Catalog:
    basis: Basis
    id: str
    objects: Mapping[str, bytes]
    families: Mapping[str, Family]
    relations: Mapping[str, Relation]
    presets: Mapping[str, Relation]
    by_name: Mapping[str, str]

    @classmethod
    def empty(cls, basis=None):
        basis = basis or serving()
        blank = frozen({})
        return cls(basis, identity([basis.id, []]), blank, blank, blank, blank, blank)

    @classmethod
    def bundled(cls):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        shipped = root / "contributions"
        if not shipped.is_dir() and root.parent.name == "framework":
            shipped = root.parents[1] / "library"
        return cls.empty().extend(directory(shipped))

    def extend(self, packages):
        objects, families = dict(self.objects), dict(self.families)
        names, relations = dict(self.by_name), dict(self.relations)
        signatures = {entry.signature for entry in families.values()}
        for key, raw in ordered(packages, self.objects):
            if raw["kind"] == "rewrite":
                entry = read_family(key, raw, self.basis, families)
                require(entry.name not in names, f"Name already bound: {entry.name}")
                require(entry.signature not in signatures, "Duplicate realization family")
                if "trial" in raw:
                    require(raw["trial"]["baseline"] in families, "Baseline must be a construction")
                    _trial(entry, raw["trial"], families, self.basis)
                signatures.add(entry.signature)
                names[entry.name] = key
                families[key] = entry
            else:
                relations[key] = read_relation(key, raw, self.basis, families)
            objects[key] = canonical(raw)
        presets = _relations(relations)
        snapshot = identity([self.basis.id, sorted(objects)])
        return Catalog(
            self.basis,
            snapshot,
            frozen(objects),
            frozen(families),
            frozen(relations),
            presets,
            frozen(names),
        )

    def family(self, entry):
        require(isinstance(entry, str), "Invalid family reference")
        key = self.by_name.get(entry, entry)
        require(key in self.families, f"Unknown family {entry!r}")
        return self.families[key]

    def get(self, key):
        require(reference(key) in self.objects, "Unknown object")
        return json.loads(self.objects[key])

    def resolve(self, entry, parameters=None):
        return resolve(self, entry, parameters)

    def equivalents(self, entry, facts=()):
        facts = frozenset(facts)
        require(facts == self.basis.environment(facts), "Unexpected equality context")
        self.basis.check_facts(facts)
        classes = Classes(self.relations.values(), facts)
        root = classes.root(self.family(entry).id)
        return sorted(key for key in self.families if classes.root(key) == root)

    def inspect(self, entry, parameters=None):
        result = self.resolve(entry, parameters)
        return dict(
            snapshot=self.id,
            **result.describe(),
            original=result.original.describe(),
            current=result.family.describe(),
            equivalents=self.equivalents(entry),
            implementation=result.family.bind(result.values),
        )

    def search(self, *, native=None):
        from .index import Search

        return Search(self, native=native)
