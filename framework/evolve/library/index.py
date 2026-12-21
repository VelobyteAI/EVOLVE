from collections.abc import Mapping
from dataclasses import dataclass, replace
from heapq import merge
from itertools import islice

from .construction import Family
from .data import frozen, identity, integer, require


@dataclass(frozen=True, slots=True)
class Choice:
    entry: str
    parameters: Mapping
    snapshot: str

    def describe(self):
        return {"entry": self.entry, "parameters": dict(self.parameters), "snapshot": self.snapshot}


@dataclass(frozen=True, slots=True)
class Offer:
    family: Family
    snapshot: str
    start: int
    missing: frozenset[str]

    def describe(self):
        return dict(
            self.family.describe(), start=self.start, missing=sorted(self.missing), snapshot=self.snapshot
        )

    def bind(self, point=None):
        require(not self.missing, f"Missing facts: {sorted(self.missing)}")
        return Choice(self.family.id, frozen(self.family.domain.bind(point)), self.snapshot)


@dataclass(frozen=True, slots=True)
class Plan:
    snapshot: str
    program: tuple[str, ...]
    choices: tuple[Choice, ...]
    calls: tuple[tuple[str, Mapping], ...]
    facts: frozenset[str]
    locks: tuple[tuple[int, str], ...] = ()

    regions: tuple[tuple[int, "Plan"], ...] = ()

    def parameters(self, transition, occurrence=0):
        integer(occurrence, minimum=0)
        for name, (_, values) in zip(self.program, self.calls, strict=True):
            if name == transition:
                if not occurrence:
                    return values
                occurrence -= 1
        raise ValueError(f"Unbound transition {transition}")

    def nest(self, regions):
        parts = []
        for index, child in regions:
            integer(index, minimum=0, maximum=65535)
            require(
                isinstance(child, Plan) and child.snapshot == self.snapshot, "Different component snapshot"
            )
            parts.append((index, child))
        require(len(dict(parts)) == len(parts), "Repeated component")
        return replace(self, regions=tuple(sorted(parts)))

    def walk(self, path=()):
        yield path, self
        for index, child in self.regions:
            yield from child.walk((*path, index))

    def restrict(self, locks):
        fixed = set(self.locks)
        for index, key in locks:
            integer(index, minimum=0, maximum=len(self.calls) - 1)
            require(type(key) is str and key in self.calls[index][1], f"Unknown lock {index}.{key}")
            fixed.add((index, key))
        return replace(self, locks=tuple(sorted(fixed)))

    def respects(self, earlier):
        if self.program != earlier.program:
            return False
        if self.regions and earlier.regions:
            previous = dict(earlier.regions)
            if previous.keys() != dict(self.regions).keys() or any(
                not point.respects(previous[k]) for k, point in self.regions
            ):
                return False
        for i, key in earlier.locks:
            op, args = self.calls[i]
            old, values = earlier.calls[i]
            if op != old or key not in args or args[key] != values[key]:
                return False
        return True

    def refinement(self, earlier):
        require(self.respects(earlier), "Changed a locked implementation control")
        result = self.restrict(earlier.locks)
        if not earlier.regions:
            return result
        if not self.regions:
            return result.nest(earlier.regions)
        previous = dict(earlier.regions)
        return result.nest((index, child.refinement(previous[index])) for index, child in self.regions)

    def describe(self):
        return dict(
            snapshot=self.snapshot,
            **(
                dict(regions=[dict(index=i, plan=p.describe()) for i, p in self.regions])
                if self.regions
                else {}
            ),
            match=list(self.program),
            facts=sorted(self.facts),
            locks=list(self.locks),
            choices=[s.describe() for s in self.choices],
            calls=[dict(op=op, args=dict(args)) for op, args in self.calls],
        )

    @property
    def id(self):
        return identity(self.describe())


class Binder:
    def __init__(self, catalog):
        self.catalog = catalog

    def combine(self, axes, **options):
        from .hierarchy import combine

        return combine(self, axes, **options)

    def refine(self, entry, point=None, *, locks=()):
        resolved = self.catalog.resolve(entry, point)
        active = resolved.family
        coords = active.coordinates()
        equations = []
        for slot in locks:
            require(slot in coords, f"Unknown implementation coordinate {slot!r}")
            term = coords[slot]
            equations.append((term, term.value(resolved.values)))
        return active.domain.restrict(resolved.values, equations)

    def choice(self, entry, parameters=None):
        r = self.catalog.resolve(entry, parameters)
        return Choice(r.family.id, r.values, self.catalog.id)

    def replace(self, plan, entry, point=None, *, start=None, context=(), incoming=()):
        require(plan.snapshot == self.catalog.id, "Stale input plan")
        pattern = self.catalog.family(entry).pattern
        cuts = {0: 0}
        extent = 0
        for i, choice in enumerate(plan.choices, 1):
            extent += len(self.catalog.family(choice.entry).pattern)
            cuts[extent] = i
        if start is not None:
            integer(start, minimum=0, maximum=extent - 1)
        hits = [
            i
            for i in cuts
            if (start is None or i == start)
            and i + len(pattern) in cuts
            and plan.program[i : i + len(pattern)] == pattern
        ]
        require(len(hits) == 1, "Choose one matching region aligned to complete constructions")
        at = hits[0]
        controls = (
            *plan.choices[: cuts[at]],
            self.choice(entry, point),
            *plan.choices[cuts[at + len(pattern)] :],
        )
        return self.compose(plan.program, controls, context=context, incoming=incoming).refinement(plan)

    def compose(self, program, choices, *, context=(), incoming=()):
        catalog = self.catalog
        base = getattr(catalog, "selection", catalog)
        adapters = getattr(base, "adapters", {})
        contract = getattr(base, "contract", None)
        context = frozenset(context)
        bases = (catalog.basis, *adapters.values())
        require(context == frozenset().union(*(b.environment(context) for b in bases)), "Unrecognized context facts")
        for b in bases:
            b.check_facts(context)
        program = tuple(program)
        require(program and len(program) <= 4096, "Invalid program extent")
        last = frozenset(incoming)
        require(not any(b.environment(last) for b in bases), "Ambient facts must come from the context")
        calls, selected = [], []
        for selection in choices:
            require(isinstance(selection, Choice) and selection.snapshot == catalog.id, "Stale or invalid selection")
            entry = catalog.family(selection.entry)
            require(entry.id not in catalog.presets, "Resolve the preset first")
            offset = len(calls)
            require(program[offset : offset + len(entry.pattern)] == entry.pattern, "Selected region mismatch")
            entry_basis = contract(entry) if contract else catalog.basis
            require(
                entry.needs <= last | entry_basis.environment(context) | (context & entry.needs),
                f"Missing guarantees for {entry.name}: {entry.needs - last - context}",
            )
            values = entry.domain.bind(selection.parameters)
            selected.append(Choice(entry.id, frozen(values), catalog.id))
            for step, call in zip(entry.bind(values), entry.calls, strict=True):
                kernel = call.contract(entry_basis)
                require(kernel.needs <= last | context, "Unsatisfied implementation premise")
                values = kernel.controls.bind({k: v for k, v in step["args"].items() if not k.startswith("@")})
                values.update({k: v for k, v in step["args"].items() if k.startswith("@")})
                calls.append((step["op"], frozen(values)))
                last = kernel.emits
        require(len(calls) == len(program), "Incomplete program")
        return Plan(catalog.id, program, tuple(selected), tuple(calls), last)


class Search(Binder):
    def __init__(self, catalog, *, native=None):
        from .eclass import adjacency

        super().__init__(catalog)
        self.adjacent = adjacency(catalog)
        postings = {}
        for key, family in catalog.families.items():
            if key not in catalog.presets:
                postings.setdefault(family.pattern, []).append(key)
        self.postings = {pattern: tuple(sorted(keys)) for pattern, keys in postings.items()}
        lengths = {}
        self.scopes = {}
        for pattern, keys in self.postings.items():
            lengths.setdefault(pattern[0], set()).add(len(pattern))
            groups = {}
            for key in keys:
                groups.setdefault(catalog.families[key].needs, []).append(key)
            self.scopes[pattern] = tuple((needs, tuple(group)) for needs, group in groups.items())
        self.lengths = {op: tuple(sorted(values)) for op, values in lengths.items()}
        self.factory = native
        self.native = native(self.postings) if native is not None else None

    def equivalents(self, entry, parameters=None, **options):
        from .eclass import component

        return component(self, entry, parameters, **options)

    def congruent(self, plan, **options):
        from .congruence import alternatives

        return alternatives(self, plan, **options)

    def patterns(self, program, start):
        if start >= len(program):
            return
        for n in self.lengths.get(program[start], ()):
            if start + n > len(program):
                break
            pattern = tuple(program[start : start + n])
            if pattern in self.postings:
                yield pattern

    def eligible(self, pattern, facts):
        scopes = self.scopes[pattern]
        if len(scopes) == 1:
            needs, keys = scopes[0]
            return keys if needs <= facts else ()
        return merge(*(keys for needs, keys in scopes if needs <= facts))

    def _candidates(self, program, start, facts, pending):
        for pattern in self.patterns(program, start):
            yield from self.postings[pattern] if pending else self.eligible(pattern, facts)

    def match(self, program, *, start=0, facts=(), pending=False, limit=None):
        integer(start, minimum=0, maximum=len(program))
        if limit is not None:
            integer(limit, minimum=0)
        facts = frozenset(facts)
        for key in self._candidates(program, start, facts, pending):
            if limit == 0:
                break
            family = self.catalog.families[key]
            missing = family.needs - facts
            if pending or not missing:
                yield Offer(family, self.catalog.id, start, missing)
                if limit is not None:
                    limit -= 1

    def paths(self, program, *, context=(), incoming=(), limit=100, budget=10000, eligible=None):
        from .strategies import enumerate_paths

        return islice(
            enumerate_paths(
                self, tuple(program), frozenset(context), frozenset(incoming), budget, eligible=eligible
            ),
            integer(limit, minimum=0),
        )
