from collections import deque

from .data import integer


def _samples(search, plan, context, locks, budget):
    offset = 0
    iterators = deque()
    for i, choice in enumerate(plan.choices):
        family = search.catalog.family(choice.entry)
        selected = [
            (pos - offset, name) for pos, name in locks if offset <= pos < offset + len(family.calls)
        ]
        domain = search.refine(choice.entry, choice.parameters, locks=selected)
        if domain.parameters:
            iterators.append((i, domain.points(budget=budget)))
        offset += len(family.calls)
    while iterators:
        i, samples = iterators.popleft()
        point = next(samples, None)
        if point is None:
            continue
        iterators.append((i, samples))
        chosen = list(plan.choices)
        if point == chosen[i].parameters:
            continue
        chosen[i] = search.choice(chosen[i].entry, point)
        yield search.compose(plan.program, chosen, context=context)


def candidates(search, baseline, *, context, limit, budget=10000, locks=(), eligible=None):
    integer(limit, minimum=1, maximum=256)
    integer(budget, minimum=1)
    baseline = search.compose(baseline.program, baseline.choices, context=context).refinement(baseline)
    baseline = baseline.restrict(locks)
    locks = baseline.locks

    def key(plan):
        return tuple((op, tuple(sorted(args.items()))) for op, args in plan.calls)

    seen = {key(baseline)}
    yield baseline
    if limit == 1:
        return
    streams = deque([_samples(search, baseline, context, locks, budget)])
    for plan in search.paths(
        baseline.program, context=context, limit=limit, budget=budget, eligible=eligible
    ):
        if not plan.respects(baseline) or key(plan) in seen:
            continue
        seen.add(key(plan))
        yield plan.refinement(baseline)
        streams.append(_samples(search, plan, context, locks, budget))
        if len(seen) >= max(2, limit // 2):
            break
    while streams and len(seen) < limit and budget > 0:
        budget -= 1
        it = streams.popleft()
        plan = next(it, None)
        if plan is not None:
            streams.append(it)
            if key(plan) not in seen:
                seen.add(key(plan))
                yield plan.refinement(baseline)
