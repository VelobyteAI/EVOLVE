"""Incremental matching for ordered contract regions, retaining structural matches only."""

from dataclasses import dataclass

from .construction import MAX_CALLS
from .data import integer, require, symbol
from .index import Offer


def _matches(search, program, begin, end):
    if search.native is not None:
        for i in range(begin, end, 4096):
            n = min(end - i, 4096)
            for offset, signature in search.native.scan(program[i : i + n + MAX_CALLS - 1], n):
                yield i + offset, signature
    else:
        for start in range(begin, end):
            for signature in search.patterns(program, start):
                yield start, signature


@dataclass(frozen=True, slots=True)
class Revision:
    """Rows store pattern IDs instead of duplicating all equivalent realizations."""

    search: object
    program: tuple
    rows: tuple

    @classmethod
    def build(cls, search, program):
        program = tuple(map(symbol, program))
        return cls(search, program, tuple(_matches(search, program, 0, len(program))))

    def edit(self, start, count, replacement):
        integer(start, minimum=0, maximum=len(self.program))
        integer(count, minimum=0, maximum=len(self.program) - start)
        replacement = tuple(map(symbol, replacement))
        program = self.program[:start] + replacement + self.program[start + count :]
        first = max(0, start - MAX_CALLS + 1)
        before = [(i, p) for i, p in self.rows if i < first]
        after = [(i + len(replacement) - count, p) for i, p in self.rows if i >= start + count]
        changed = list(_matches(self.search, program, first, start + len(replacement)))
        return Revision(self.search, program, tuple(before + changed + after))

    def refresh(self, search):
        require(search.catalog.basis.id == self.search.catalog.basis.id, "Changed interpretation")
        old, new = self.search.postings.keys(), search.postings.keys()
        if new == old:
            return Revision(search, self.program, self.rows)
        # Reuse existing rows for unchanged signatures. Rebind eligibility at query time.
        kept = [(i, p) for i, p in self.rows if p in new]
        added = new - old
        if added:
            starts = {}
            for p in added:
                starts.setdefault(p[0], set()).add(len(p))
            for i, op in enumerate(self.program):
                for length in starts.get(op, ()):
                    if i + length <= len(self.program):
                        pattern = self.program[i : i + length]
                        if pattern in added:
                            kept.append((i, pattern))
            kept.sort(key=lambda row: (row[0], len(row[1])))
        return Revision(search, self.program, tuple(kept))

    def offers(self, facts_at):
        for start, pattern in self.rows:
            facts = frozenset(facts_at(start))
            for key in self.search.eligible(pattern, facts):
                family = self.search.catalog.families[key]
                yield Offer(family, self.search.catalog.id, start, frozenset())
