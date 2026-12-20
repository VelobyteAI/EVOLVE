"""Measure declared callable controls and engine bindings under one output check."""

from argparse import Namespace
from contextlib import AsyncExitStack

from ..library.data import require
from ..library.grid import choices
from .bench import save
from .program import selection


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
    source, space, initial = selection(args)
    controls = choices(space.search(), initial, args.vary, limit=args.program_budget)
    require(len(controls) > 1, "No alternative program binding satisfies the chosen grid")
    # Never save a provisional winner. Finish all checks first.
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
    return dict(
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
