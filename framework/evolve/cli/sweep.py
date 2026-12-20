import json
from argparse import Namespace
from contextlib import AsyncExitStack

from ..library.data import canonical, require
from ..library.grid import choices
from .bench import save
from .program import selection


def bindings(args, grid):
    source, space, initial = selection(args)
    controls = choices(space.search(), initial, grid, limit=args.program_budget)
    require(len(controls) > 1, "No alternative program binding satisfies the chosen grid")
    return source, space, controls


def startup(args):
    if args.plan:
        require(args.plan.stat().st_size <= 2**20, "Plan file too large")
        args.winner = json.loads(args.plan.read_bytes())
        require(type(args.winner) is dict and "execution" in args.winner, "Supply a measured selection")
    grid = getattr(args, "tune", None)
    if grid is None:
        require(
            "program" not in getattr(args, "winner", {}), "The file does not authorize program selection"
        )
        from .program import provider

        return [provider(args) for _ in range(args.replicas)]
    source, space, controls = bindings(args, grid)
    args.bindings = [choice.describe() for choice in controls]
    target = controls[0]
    if args.plan:
        winner = args.winner.get("program")
        target = next(
            (point for point in controls if canonical(point.describe()) == canonical(winner)), None
        )
        require(target is not None, "Selected program is outside the deployment grid")
    args.selected_program = target.describe()
    return [source.realize(space, target) for _ in range(args.replicas)]


async def _one(source, space, choice, args, catalog, controller, execute):
    async with AsyncExitStack() as stack:
        providers = []
        for _ in range(args.replicas):
            p = source.realize(space, choice)
            providers.append(p)
            close = getattr(p, "close", None)
            if close is not None:
                from inspect import iscoroutinefunction

                if iscoroutinefunction(close):
                    stack.push_async_callback(close)
                else:
                    stack.callback(close)
        result = await execute(args, catalog, providers, controller)
        result["program"] = choice.describe()
        result["service"] = providers[0].contract.service_id
        return result


async def sweep(args, catalog, controller, execute):
    source, space, controls = bindings(args, args.vary)
    session = Namespace(**{**vars(args), "save_plan": None})
    results = []
    for choice in controls:
        result = await _one(source, space, choice, session, catalog, controller, execute)
        if results:
            require(result["service"] == results[0]["service"], "This grid changes the served contract")
            require(result["output"] == results[0]["output"], "Output disagreement across programs")
        results.append(result)

    def best_time(row):
        return min(item["median_ns"] for item in row["results"])

    best = min(results, key=best_time)
    if args.save_plan:
        save(args.save_plan, best, program=best["program"])
    from ..observation.reports import evaluation
    from ..participation.outbox import batch

    def report():
        for result in results:
            yield from evaluation(result, catalog, (space, result["program"]), winner=result is best)

    return dict(
        sharing=batch("measurement", report),
        scope="sequential resident program groups, interleaved plans per group",
        snapshot=catalog.id,
        program_revision=source.revision,
        programs=len(results),
        plans=sum(len(item["results"]) for item in results),
        fastest_sampled=dict(
            program=best["program"], plan=best["fastest_sampled"], execution=best["execution"]
        ),
        results=results,
    )
