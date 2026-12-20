"""Bounded callers of the public matching, domain and composition interface."""

from .data import BudgetExceeded, integer


def enumerate_paths(search, program, context, incoming, budget):
    integer(budget, minimum=1)
    stack = []
    chosen = []
    start, current = 0, incoming
    while True:
        if start == len(program):
            yield search.compose(program, chosen, context=context, incoming=incoming)
        else:
            it = search.match(program, start=start, facts=current | context)
            stack.append((start, it))
        while stack:
            start, it = stack[-1]
            if len(chosen) >= len(stack):
                chosen.pop()
            next_offer = next(it, None)
            if next_offer is None:
                stack.pop()
                continue
            if budget == 0:
                raise BudgetExceeded("Composition budget exhausted")
            budget -= 1
            chosen.append(next_offer.bind())
            current = next_offer.family.emits
            start += len(next_offer.family.pattern)
            break
        else:
            return


def neighborhood(search, plan, *, context=(), incoming=(), budget=10000):
    """Visit one family at a time, testing its declared domain against the whole plan."""
    integer(budget, minimum=1)
    yield search.compose(plan.program, plan.choices, context=context, incoming=incoming).refinement(plan)
    offset = 0
    for i, choice in enumerate(plan.choices):
        entry = search.catalog.family(choice.entry)
        locks = [(j - offset, k) for j, k in plan.locks if offset <= j < offset + len(entry.calls)]
        domain = search.refine(entry.id, choice.parameters, locks=locks)
        offset += len(entry.calls)
        for values in domain.points(budget=budget):
            if values != choice.parameters:
                if budget == 0:
                    return
                selections = list(plan.choices)
                selections[i] = search.choice(entry.id, values)
                yield search.compose(
                    plan.program, selections, context=context, incoming=incoming
                ).refinement(plan)
                budget -= 1
                if budget == 0:
                    return
