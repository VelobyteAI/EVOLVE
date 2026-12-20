from .request import ServingError


async def decision(programs, selection, index, options, preferred, pressure, position):
    arguments = selection.plan.calls[index][1]
    if "@program" not in arguments:
        return preferred
    ordered = [preferred, *(k for k in options if k != preferred)]
    rank = await programs.choose(arguments, len(ordered), pressure, position)
    return ordered[rank - 1]


async def assign(fleet, item, initial):
    try:
        members = [w.index for w in fleet.instances if w.available]
        choice = await decision(
            fleet.programs,
            item.assignment,
            0,
            members,
            initial.index,
            len(fleet._requests),
            len(item.prompt),
        )
        if item.closed:
            fleet.retire(item)
            return
        target = fleet.instances[choice]
        if not target.available:
            raise ServingError("Selected worker unavailable")
        if target is not initial:
            initial.load -= 1
            target.load += 1
            item.owner = target.index
        target.offer(item)
    except Exception as error:
        item.end("error", error)
        fleet.retire(item)


async def destination(fleet, item, source):
    if item.next_owner is not None:
        return fleet.instances[item.next_owner]
    initial = fleet._select(item.prompt, item.assignment, exclude=source.index)
    if "@program" not in item.assignment.plan.calls[2][1]:
        return initial
    options = [w.index for w in fleet.instances if w.available and w is not source]
    chosen = await decision(
        fleet.programs, item.assignment, 2, options, initial.index, len(fleet._requests), item.offset
    )
    return fleet.instances[chosen]
