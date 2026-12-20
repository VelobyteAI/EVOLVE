from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from egglog import EGraph, Expr, eq, function, i64, i64Like, relation, rule, ruleset, set_, union, vars_

from .data import BudgetExceeded, integer, require


@function(merge=lambda old, new: old.min(new))
def cost(node: i64Like) -> i64: ...


edge = relation("vs_edge", i64, i64, i64)
i, j, w, c = vars_("i j w c", i64)
propagate = ruleset(rule(edge(i, j, w), eq(cost(j)).to(c)).then(set_(cost(i)).to(c + w)))


def cheapest(search, program, score, *, context=(), incoming=(), points=None, budget=4096):
    integer(budget, minimum=1, maximum=1_000_000)
    require(0 < len(program) <= 4096, "Expected a bounded nonempty program")
    graph = EGraph()
    program, context, incoming = tuple(program), frozenset(context), frozenset(incoming)
    graph.register(set_(cost(0)).to(0))
    by_start = defaultdict(list)
    states = {(0, incoming): 1}
    frontier = [(0, incoming)]
    remaining = budget
    for pos, local in frontier:
        source = states[pos, local]
        for offer in search.match(program, start=pos, facts=context | local):
            remaining -= 1
            if remaining < 0:
                raise BudgetExceeded("Egglog offer budget exhausted")
            end = pos + len(offer.family.pattern)
            values = points(offer) if points else [None]
            for value in values:
                if remaining == 0:
                    raise BudgetExceeded("Egglog point budget exhausted")
                remaining -= 1
                choice = offer.bind(value)
                weight = integer(score(offer, choice), minimum=0, maximum=10**12)
                key = end, offer.family.emits
                if end == len(program):
                    dest = 0
                else:
                    if key not in states:
                        states[key] = len(states) + 1
                        frontier.append(key)
                    dest = states[key]
                by_start[source].append((weight, dest, choice))
                graph.register(edge(source, dest, weight))
    graph.run(propagate * len(program))
    costs = {0: 0}
    for pos, local in sorted(frontier, key=lambda pair: -pair[0]):
        source = states[pos, local]
        if any(dest in costs for _, dest, _ in by_start[source]):
            costs[source] = int(graph.extract(cost(source)).value)
    require(1 in costs, "No complete plan")
    here, selected = 1, []
    while here:
        weight, here, choice = next(
            row for row in by_start[here] if row[1] in costs and row[0] + costs[row[1]] == costs[here]
        )
        selected.append(choice)
    return costs[1], search.compose(program, selected, context=context, incoming=incoming)


class Point(Expr):
    def __init__(self, occurrence: i64Like, number: i64Like) -> None: ...


@function(merge=lambda old, new: old.min(new))
def best(point: Point) -> i64: ...


equivalent = relation("vs_pointwise_equality", Point, Point)
a, b = vars_("a b", Point)
join = ruleset(rule(equivalent(a, b)).then(union(a).with_(b)))


@dataclass(frozen=True, slots=True)
class Selection:
    cost: int
    plan: object
    proofs: tuple
    points: int


def saturate(search, plan, score, *, context=(), incoming=(), budget=4096):
    integer(budget, minimum=1, maximum=1_000_000)
    context, incoming = frozenset(context), frozenset(incoming)
    checked = search.compose(plan.program, plan.choices, context=context, incoming=incoming).refinement(
        plan
    )
    require(plan.id == checked.id, "Invalid or stale initial plan")
    graph = EGraph()
    remaining = budget
    multiplier = budget + 1
    choices = {}
    seeds = []
    work = 0
    facts = incoming

    def spend():
        nonlocal remaining
        if remaining == 0:
            raise BudgetExceeded("Egglog equivalence budget exhausted")
        remaining -= 1

    def key(c):
        return c.entry, tuple(c.parameters.items())

    for index, current in enumerate(checked.choices):
        terms = {}
        for member in search.equivalents(
            current.entry,
            current.parameters,
            facts=context | facts,
            historical=True,
            budget=budget,
            charge=spend,
        ):
            term = Point(index, work)
            work += 1
            terms[key(member.choice)] = term
            if member.parent is None:
                seeds.append(term)
            else:
                graph.register(equivalent(terms[key(member.parent)], term))
            if member.historical:
                continue
            proposed = list(checked.choices)
            proposed[index] = member.choice
            local = search.compose(checked.program, proposed, context=context, incoming=incoming)
            if not local.respects(checked):
                continue
            weight = integer(score(index, member.choice), minimum=0, maximum=10**12)
            code = weight * multiplier + work
            choices[index, code] = member
            graph.register(set_(best(term)).to(code))
        facts = search.catalog.family(current.entry).emits

    graph.run(join * 1)
    selected, paths, total = [], [], 0
    for index, node in enumerate(seeds):
        code = int(graph.extract(best(node)).value)
        require((index, code) in choices, "Egglog returned an unknown or locked point")
        member = choices[index, code]
        total += code // multiplier
        selected.append(member.choice)
        paths.append(member.proofs)
    result = search.compose(checked.program, selected, context=context, incoming=incoming)
    return Selection(total, result.refinement(checked), tuple(paths), work)


def congruent(search, plan, score, *, context=(), incoming=(), budget=4096):
    graph = EGraph()
    first = Point(0, 0)
    choices = []
    factor = budget + 1
    for i, member in enumerate(search.congruent(plan, context=context, incoming=incoming, budget=budget)):
        rank = integer(score(member.plan), minimum=0, maximum=10**12)
        term = Point(0, i)
        graph.register(set_(best(term)).to(rank * factor + i))
        if i:
            graph.register(equivalent(first, term))
        choices.append(member)
    graph.run(join * 1)
    code = int(graph.extract(best(first)).value)
    chosen = choices[code % factor]
    bound = search.compose(
        plan.program, chosen.plan.choices, context=context, incoming=incoming
    ).refinement(plan)
    require(bound.id == chosen.plan.id, "Unrecognized contextual choice")
    return Selection(code // factor, bound, chosen.history, len(choices))


def joint(search, axes, score, *, contexts=None, incoming=None, limit=100, budget=10000):
    graph = EGraph()
    graph.register(set_(cost(0)).to(0))
    options = dict(contexts=contexts, incoming=incoming, limit=limit, budget=budget)
    factor = integer(limit, minimum=1, maximum=1000000)
    choices = []
    for i, plan in enumerate(search.combine(axes, **options)):
        rank = integer(score(plan), minimum=0, maximum=10**12)
        graph.register(edge(1, 0, rank * factor + i))
        choices.append(plan)
    require(choices, "No legal joint candidate")
    graph.run(propagate * 1)
    value = int(graph.extract(cost(1)).value)
    selected = choices[value % factor]
    parts = {path: (node.nest(()),) for path, node in selected.walk()}
    checked = next(search.combine(parts, **options))
    require(checked.id == selected.id, "Changed contextual solution")
    return Selection(value // factor, checked, (), len(choices))
