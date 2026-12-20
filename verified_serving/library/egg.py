"""Optional positive-cost plan extraction through bounded Egglog propagation.

Equality is used only for the minimum cost of the same remaining obligation.
Two plans satisfying a specification do not thereby become equivalent.
"""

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
    """Find the least additive cost under the supplied per-offer sampler.

    The default binds one point per offer. Pass points(offer) to select
    different points, including the full finite domain for small spaces.
    """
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
    # The match DAG is strictly forward in the program. No path has more
    # edges than the number of logical operations.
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
    """Graph-local ID of a binding under a fixed occurrence and its exact assumptions."""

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
    """Unify exact equalities and preset images, then extract a legal implementation.

    Each point has a unique identity even when it joins another e-class.
    Historical points connect the class but are never extracted. The minimum
    assumes the supplied score is additive across the selected regions.
    """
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
            # Lexicographic (cost, arrival order) fits in a signed i64 at the stated limits.
            code = weight * multiplier + work
            choices[index, code] = member
            graph.register(set_(best(term)).to(code))
        facts = search.catalog.family(current.entry).emits

    # The complete bounded set of proof edges is already present. A single
    # union pass followed by congruence closure saturates this ruleset.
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
