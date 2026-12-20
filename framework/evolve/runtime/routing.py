import asyncio

from ..observation import probes
from .request import ServingError


def prefer(options, prompt, policy, load, turn):
    if not options:
        raise ServingError("No eligible placement")
    if policy == "least_loaded":
        return min(options, key=load)
    if policy == "affinity":
        return options[hash(prompt[:64]) % len(options)]
    return options[next(turn) % len(options)]


async def decision(programs, selection, transition, options, preferred, pressure, position):
    arguments = selection.plan.parameters(transition)
    if "@program" not in arguments:
        return preferred
    ordered = [preferred, *(k for k in options if k != preferred)]
    rank = await programs.choose(arguments, len(ordered), pressure, position)
    return ordered[rank - 1]


async def _choose(fleet, item, *, initial=None):
    moving = initial is None
    position = item.offset if moving else len(item.prompt)

    def eligible(worker):
        excluded = item.owner if moving else item.next_owner
        return worker.index != excluded and worker.available and fleet.ledger.eligible(item, worker.index)

    options = [w for w in fleet.instances if eligible(w)]
    while options and not item.closed:
        preferred = initial if initial in options else fleet._prefer(item.prompt, item.assignment, options)
        index = await decision(
            fleet.programs,
            item.assignment,
            "handoff" if moving else "route",
            [w.index for w in options],
            preferred.index,
            len(fleet._requests),
            position,
        )
        target = fleet.instances[index]
        if item.closed:
            break
        if eligible(target):
            fleet.ledger.bind(item, index, moving=moving)
            return target
        options = [w for w in options if eligible(w)]
    raise ServingError("Request closed or no eligible worker remains")


async def assign(fleet, item, initial):
    try:
        start = probes.now()
        target = await _choose(fleet, item, initial=initial)
        if target is not initial:
            initial.load -= 1
            target.load += 1
            item.owner = target.index
        probes.route(start, item, initial.index, 2)
        target.offer(item)
    except (Exception, asyncio.CancelledError) as error:
        item.end("error", error)
        fleet.retire(item)


async def destination(fleet, item):
    if item.next_owner is not None:
        return fleet.instances[item.next_owner]
    return await _choose(fleet, item)
