from collections import deque
from dataclasses import dataclass

from .data import BudgetExceeded, Invalid, integer, require
from .eclass import component
from .expr import expression
from .index import Plan


@dataclass(frozen=True, slots=True)
class Change:
    start: int
    stop: int
    replaced: tuple[str, ...]
    chosen: tuple[str, ...]
    proofs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Alternative:
    plan: Plan
    history: tuple[Change, ...]

    def describe(self):
        from dataclasses import asdict

        return dict(**self.plan.describe(), id=self.plan.id, history=[asdict(e) for e in self.history])


class Limit:
    def __init__(self, count):
        self.left = integer(count, minimum=1, maximum=1_000_000)

    def spend(self, amount=1):
        if amount > self.left:
            raise BudgetExceeded("Equivalence search exhausted its work budget")
        self.left -= amount


def _parts(search, choice, limit):
    catalog = search.catalog
    family = catalog.family(choice.entry)
    if not family.dependencies:
        return None
    children = []
    for row in catalog.get(choice.entry)["plan"]:
        limit.spend()
        if "use" not in row:
            return None
        point = {
            k: expression(v, family.domain.parameters).value(choice.parameters)
            for k, v in row["args"].items()
        }
        children.append(search.choice(row["use"], point))
    return tuple(children)


def _exact(search, plan, start, stop, context, incoming, limit):
    for offer in search.match(plan.program, start=start, facts=context | incoming):
        limit.spend()
        family = offer.family
        end = start + len(family.calls)
        if end > stop:
            continue
        region = plan.calls[start:end]
        conditions = []
        for call, (op, args) in zip(family.calls, region, strict=True):
            if call.op != op or call.args.keys() != args.keys():
                break
            conditions.extend((term, args[key]) for key, term in call.args.items())
        else:
            for point in family.domain.points(
                equations=conditions, budget=max(limit.left, 1), charge=limit.spend
            ):
                limit.spend()
                yield end, offer.bind(point), family.emits


def _cover(search, plan, start, stop, context, incoming, limit):
    if start == stop:
        yield ()
        return
    for end, choice, facts in _exact(search, plan, start, stop, context, incoming, limit):
        for rest in _cover(search, plan, end, stop, context, facts, limit):
            yield (choice, *rest)


def _candidates(search, plan, context, incoming, limit):
    cuts = [0]
    for choice in plan.choices:
        cuts.append(cuts[-1] + len(search.catalog.family(choice.entry).calls))
    local = incoming
    for i, choice in enumerate(plan.choices):
        start = cuts[i]
        family = search.catalog.family(choice.entry)
        children = _parts(search, choice, limit)
        if children:
            yield i, i + 1, start, cuts[i + 1], children, ()
        members = component(
            search,
            choice.entry,
            choice.parameters,
            facts=context | local,
            budget=max(limit.left, 1),
            charge=limit.spend,
        )
        for member in members:
            if member.choice != choice:
                yield i, i + 1, start, cuts[i + 1], (member.choice,), member.proofs
        for end, other, facts in _exact(search, plan, start, cuts[-1], context, local, limit):
            if other == choice:
                continue
            j = i + 1
            while cuts[j] < end:
                j += 1
            for tail in _cover(search, plan, end, cuts[j], context, facts, limit):
                yield i, j, start, cuts[j], (other, *tail), ()
        local = family.emits


def alternatives(search, plan, *, context=(), incoming=(), budget=4096):
    context, incoming = frozenset(context), frozenset(incoming)
    limit = Limit(budget)

    def bind(parts):
        limit.spend(len(parts))
        return search.compose(plan.program, parts, context=context, incoming=incoming).refinement(plan)

    original = bind(plan.choices)
    require(original.id == plan.id, "Stale equivalence seed")
    queue = deque([Alternative(original, ())])
    seen = {original.id}
    while queue:
        current = queue.popleft()
        picks = current.plan.choices
        yield current
        for i, j, start, stop, parts, proofs in _candidates(search, current.plan, context, incoming, limit):
            try:
                new = bind(picks[:i] + parts + picks[j:])
            except BudgetExceeded:
                raise
            except Invalid:
                continue
            if not proofs and new.calls != current.plan.calls:
                raise Invalid("Unproved change in a split or fusion")
            if new.id in seen:
                continue
            seen.add(new.id)
            event = Change(
                start, stop, tuple(c.entry for c in picks[i:j]), tuple(c.entry for c in parts), proofs
            )
            queue.append(Alternative(new, (*current.history, event)))
