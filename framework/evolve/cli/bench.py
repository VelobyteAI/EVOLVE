import json
from pathlib import Path

from ..library.data import require
from ..library.manifest import read_package


def arguments(p):
    p.add_argument(
        "--refine",
        action="store_true",
        help="start from --restore and search the current library with the original locks",
    )
    p.add_argument("--trials", type=int, default=5)
    p.add_argument("--concurrency", type=int)
    p.add_argument("--max-plans", type=int, default=12)
    p.add_argument("--save-plan", type=Path, help="Write the fastest measured choices to a fresh file")
    p.add_argument(
        "--vary", type=json.loads, help="measure a grid of callable controls alongside serving plans"
    )
    p.add_argument(
        "--program-budget", type=int, default=16, help="max program bindings including the initial one"
    )
    p.add_argument("--trial", metavar="ENTRY", help="measure only a declared point and its baseline")
    p.add_argument(
        "--candidate", action="append", type=Path, default=[], help="include a local package for --trial"
    )
    p.add_argument(
        "--token-budget", type=int, default=65536, help="maximum prompt plus output tokens per trial batch"
    )


def validate(args):
    require(
        args.vary is None or not any((args.workers, args.install, args.trial, args.plan)),
        "Select a fresh local program and serving defaults with --vary",
    )
    require(not args.candidate or args.trial, "Use --candidate with --trial")
    require(
        not args.trial or not any((args.restore, args.migrate, args.plan, args.refine, args.lock)),
        "A trial supplies the exact baseline and challenger bindings",
    )


def trial(args, catalog, providers):
    from ..runtime.trials import bind

    if args.candidate:
        catalog = catalog.extend(read_package(path) for path in args.candidate)
    experiment = bind(
        catalog,
        providers,
        args.trial,
        prompt=args.prompt,
        limit=args.limit,
        concurrency=args.concurrency,
        private=args.private_prefix,
        budget=args.token_budget,
    )
    return catalog, experiment


async def execute(args, catalog, providers, controller, plan, experiment, locks):
    from ..runtime.measure import compare

    prompt = [1, 2, 3] if args.prompt is None else args.prompt
    concurrency = 4 if args.concurrency is None else args.concurrency
    if experiment:
        prompt, concurrency = experiment.prompt, experiment.concurrency
    require(concurrency <= args.max_requests, "Concurrency exceeds the installation request limit")
    require(type(prompt) in (tuple, list), "Supply a prompt array")
    require(
        (len(prompt) + args.limit) * concurrency <= args.token_budget,
        "Benchmark exceeds the per-run token budget",
    )
    result = await compare(
        catalog,
        providers,
        plan,
        prompt,
        args.limit,
        concurrency,
        args.trials,
        args.max_plans,
        locks=locks,
        controller=controller,
        private=args.private_prefix,
        challenger=experiment.candidate if experiment else None,
        configured=getattr(args, "candidates", None),
        record=args.profile.trace if getattr(args, "profile", None) else None,
    )
    if getattr(args, "profile", None):
        args.profile.trace.plans({row["plan"]: None for row in result["results"]})
    if experiment:
        result["trial"] = experiment.validate(result)
    if args.save_plan:
        save(args.save_plan, result)
    if not args.vary:
        from ..observation.reports import evaluation
        from ..participation.outbox import batch

        def report():
            if args.workers:
                return evaluation(result, catalog)
            from .program import selection

            _, space, point = selection(args)
            return evaluation(result, catalog, (space, point.describe()))

        result["sharing"] = batch("measurement", report)
    return result


def save(path, result, *, program=None):
    winner = next(row for row in result["results"] if row["plan"] == result["fastest_sampled"])
    output = dict(
        snapshot=result["snapshot"],
        plan=winner["plan"],
        execution=result["execution"],
        choices=winner["choices"],
        locks=winner["locks"],
        **(dict(regions=winner["regions"]) if "regions" in winner else {}),
    )
    if program is not None:
        output["program"] = program
    with path.open("x") as f:
        json.dump(output, f, indent=2)
        f.write("\n")
