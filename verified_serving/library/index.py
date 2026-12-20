"""Indexed discovery and exact application. Discovery confers no authority."""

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

    def restrict(self, locks):
        """Strengthen a caller constraint. A refinement may only add locks."""
        fixed = set(self.locks)
        for index, key in locks:
            integer(index, minimum=0, maximum=len(self.calls) - 1)
            require(type(key) is str and key in self.calls[index][1], f"Unknown lock {index}.{key}")
            fixed.add((index, key))
        return replace(self, locks=tuple(sorted(fixed)))

    def respects(self, earlier):
        if self.program != earlier.program:
            return False
        for i, key in earlier.locks:
            op, args = self.calls[i]
            old, values = earlier.calls[i]
            if op != old or key not in args or args[key] != values[key]:
                return False
        return True

    def refinement(self, earlier):
        require(self.respects(earlier), "Changed a locked implementation control")
        return self.restrict(earlier.locks)

    def describe(self):
        return dict(
            snapshot=self.snapshot,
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
    """Recheck a known selection without indexing unrelated entries."""

    def __init__(self, catalog):
        self.catalog = catalog

    def refine(self, entry, point=None, *, locks=()):
        """Lock concrete arguments, including ones renamed or converted to new units."""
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

    def compose(self, program, choices, *, context=(), incoming=()):
        """Recheck coverage, guards and bindings even for choices from custom optimizers."""
        catalog = self.catalog
        context = frozenset(context)
        require(context <= catalog.basis.ambient, "Unrecognized context facts")
        catalog.basis.check_facts(context)
        program = tuple(program)
        require(program and len(program) <= 4096, "Invalid program extent")
        last = frozenset(incoming)
        require(last.isdisjoint(catalog.basis.ambient), "Ambient facts must come from the context")
        calls, selected = [], []
        for selection in choices:
            require(
                isinstance(selection, Choice) and selection.snapshot == catalog.id,
                "Stale or invalid selection",
            )
            entry = catalog.family(selection.entry)
            require(entry.id not in catalog.presets, "Resolve the preset first")
            offset = len(calls)
            require(
                program[offset : offset + len(entry.pattern)] == entry.pattern, "Selected region mismatch"
            )
            require(
                entry.needs <= last | context,
                f"Missing guarantees for {entry.name}: {entry.needs - last - context}",
            )
            values = entry.domain.bind(selection.parameters)
            selected.append(Choice(entry.id, frozen(values), catalog.id))
            for step in entry.bind(values):
                kernel = catalog.basis.primitive(step["op"])
                require(kernel.needs <= last | context, "Unsatisfied implementation premise")
                values = kernel.controls.bind(step["args"])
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
        # Individual indexed dictionary lookups outperform FFI for a single
        # boundary. Reserve the native walker for batched revision scans.
        self.native = native(self.postings) if native is not None else None

    def equivalents(self, entry, parameters=None, **options):
        from .eclass import component

        return component(self, entry, parameters, **options)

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
        """Lazily return families at one boundary with their full symbolic domains."""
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

    def paths(self, program, *, context=(), incoming=(), limit=100, budget=10000):
        """Enumerate structural plans at defaults. Tuning stays separate and lazy."""
        from .strategies import enumerate_paths

        return islice(
            enumerate_paths(self, tuple(program), frozenset(context), frozenset(incoming), budget),
            integer(limit, minimum=0),
        )
