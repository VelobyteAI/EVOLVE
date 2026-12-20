"""Select trusted providers and expose an opaque callable to the execution layer."""

import asyncio
import json
from pathlib import Path

from ..library import PIPELINE
from ..library.data import integer, require
from ..library.index import Binder
from ..runtime import installation
from ..runtime.fleet import Fleet, capabilities, default_plan
from . import bench, server
from .program import add_commands as add_programs
from .program import provider as provider
from .program import provider_args


def add_commands(cmds):
    add_programs(cmds)
    for name, help_text in [
        ("demo", "run a complete local request"),
        ("serve", "serve token requests on loopback with the server extra"),
        ("benchmark", "time verified plans against the same resident callable"),
    ]:
        p = cmds.add_parser(name, help=help_text)
        provider_args(p)
        p.add_argument("--replicas", type=int, default=1)
        p.add_argument("--migrate", action="store_true")
        p.add_argument(
            "--private-prefix",
            action="store_true",
            help="allow prompt reuse in a single trusted group and select it for default plans",
        )
        p.add_argument("--plan", type=Path, help="a selected plan or a JSON array of choices")
        p.add_argument("--install", type=Path, help="retain the selected installation here")
        p.add_argument("--restore", metavar="ID", help="reopen a pin from --install")
        p.add_argument(
            "--require-library-proof",
            action="store_true",
            help="check and retain the complete library proof at install or require it at restore",
        )
        p.add_argument("--lock", action="append", default=[], metavar="POSITION.ARGUMENT")
        p.add_argument(
            "--workers",
            type=Path,
            help="launch one worker process per model argument list in a local JSON file",
        )
        p.add_argument("--controller", help="check decisions with a trusted Rattle controller executable")
        p.add_argument("--max-requests", type=int, default=256)
        p.set_defaults(callback=run)
        if name == "serve":
            server.arguments(p)
        else:
            p.add_argument("--prompt", type=json.loads, default=[1, 2, 3] if name == "demo" else None)
            p.add_argument("--limit", type=int, default=8)
        if name == "benchmark":
            bench.arguments(p)


def _read_plan(path, catalog, context, providers, controller, private):
    raw = json.loads(path.read_bytes())
    search = Binder(catalog)
    locks = []
    expected = None
    if type(raw) is dict:
        require("choices" in raw, "Expected a plan with choices")
        if "execution" in raw or "plan" in raw:
            require(
                raw.get("execution")
                == installation.execution_id(providers, controller=controller, private=private),
                "This plan was measured with a different execution binding",
            )
            expected = raw.get("plan")
            require(expected, "Missing measured plan ID")
        require(raw.get("snapshot") == catalog.id, "Plan belongs to another snapshot")
        locks = raw.get("locks", [])
        raw = raw["choices"]
    require(type(raw) is list, "Supply a list of choices")
    selections = []
    for item in raw:
        require(
            type(item) is dict
            and "entry" in item
            and not item.keys() - {"entry", "parameters", "snapshot"},
            "Invalid choice",
        )
        require(item.get("snapshot", catalog.id) == catalog.id, "Stale plan choice")
        selections.append(search.choice(item["entry"], item.get("parameters", {})))
    plan = search.compose(PIPELINE, selections, context=context).restrict(locks)
    require(expected is None or plan.id == expected, "Measured plan changed")
    return plan


async def demo(fleet, args):
    async with fleet:
        async with fleet.submit(args.prompt, limit=args.limit) as stream:
            outputs = [token async for token in stream]
        return dict(
            model=fleet.contract.model,
            contract=fleet.contract.id,
            plan=fleet.plan.id,
            snapshot=fleet.plan.snapshot,
            output=outputs,
            finish_reason=stream.result.reason,
            metrics=dict(fleet.metrics),
            instance_steps=[w.steps for w in fleet.instances],
        )


def run(args, catalog):
    return asyncio.run(_run(args, catalog))


async def _run(args, catalog):
    from contextlib import AsyncExitStack

    integer(args.replicas, minimum=1, maximum=128)
    require(not args.restore or args.install, "Provide --install with --restore")
    require(
        not args.require_library_proof or args.install,
        "Specify an installation directory with --require-library-proof",
    )
    require(not getattr(args, "refine", False) or args.restore, "Provide --restore with --refine")
    require(sum(map(bool, (args.restore, args.plan, args.migrate))) <= 1, "Select one explicit plan source")
    if args.command == "benchmark":
        bench.validate(args)
    async with AsyncExitStack() as resources:
        controller = None
        if args.controller:
            from ..runtime.controller import Rattle

            controller = await resources.enter_async_context(Rattle(args.controller))
        if getattr(args, "vary", None) is not None:
            from .sweep import sweep

            result = await sweep(args, catalog, controller, execute)
        else:
            if args.workers:
                providers = await workers(args, resources)
            else:
                providers = [provider(args) for _ in range(args.replicas)]
            result = await execute(args, catalog, providers, controller)
        if result is not None and controller:
            result["controller"] = dict(id=controller.id, checked=controller.checked)
        return result


async def workers(args, resources):
    """An operator selects trusted processes. A library package cannot supply this file."""
    from ..runtime.remote import process

    require(args.replicas == 1 and not args.capture, "Use one command per worker")
    require(
        not any(
            (
                args.provider,
                args.parameters,
                args.model != "reference",
                args.device,
                args.drafter,
                args.draft_model,
                args.width is not None,
                args.capacity is not None,
                args.context is not None,
                args.cache,
                args.revision,
                args.draft_revision,
                args.allow_download,
                args.draft_device != "cpu",
            )
        ),
        "Declare all model options in --workers",
    )
    launches = json.loads(args.workers.read_bytes())
    require(type(launches) is list and 1 <= len(launches) <= 128, "Supply a list of worker argument lists")
    require(
        all(type(argv) is list and all(type(opt) is str for opt in argv) for argv in launches),
        "Each worker takes a list of CLI arguments",
    )
    return [await resources.enter_async_context(process(*argv)) for argv in launches]


async def execute(args, catalog, providers, controller):
    context = capabilities(providers, private=args.private_prefix)
    codec, frontend = server.binding(args, providers[0].contract)
    trial = None
    if getattr(args, "trial", None):
        catalog, trial = bench.trial(args, catalog, providers)
        plan = trial.baseline
    elif args.restore:
        original, plan = installation.load(
            args.install,
            args.restore,
            providers,
            controller=controller,
            require_proof=args.require_library_proof,
            execution_only=args.command != "benchmark" or args.refine,
            frontend=frontend,
            private=args.private_prefix,
            max_requests=args.max_requests,
        )
        if getattr(args, "refine", False):
            plan = installation.refine(catalog, plan, context=context)
            if args.require_library_proof:
                from ..formal.check import check

                check(catalog)
        else:
            catalog = original
    elif args.plan:
        plan = _read_plan(args.plan, catalog, context, providers, controller, args.private_prefix)
    else:
        plan = default_plan(catalog, migrate=args.migrate, context=context, reuse=args.private_prefix)
    require(
        not args.restore or not args.lock or args.command == "benchmark",
        "A restored installation already includes its locks",
    )
    locks = []
    for raw in args.lock:
        pos, key = raw.split(".", 1)
        locks.append((int(pos), key))
    if args.command != "benchmark":
        plan = plan.restrict(locks)
    fleet = Fleet(
        catalog,
        providers,
        plan,
        max_requests=args.max_requests,
        controller=controller,
        private=args.private_prefix,
    )
    pin = args.restore
    if args.install and not pin:
        pin = installation.pin(
            args.install,
            catalog,
            plan,
            providers,
            controller=controller,
            prove=args.require_library_proof,
            frontend=frontend,
            private=args.private_prefix,
            max_requests=args.max_requests,
        )
    if args.command == "serve":
        return await server.serve(args, fleet, pin, codec, frontend)
    if args.command == "benchmark":
        result = await bench.execute(args, catalog, providers, controller, plan, trial, locks)
    else:
        result = await demo(fleet, args)
    if pin:
        key = "starting_installation" if args.command == "benchmark" else "installation"
        result[key] = pin
        proof = installation.inspect_pin(args.install, pin)["library_proof"]
        if proof:
            result[key + "_library_proof"] = proof
    if args.capture:
        result["capture"] = providers[0].capture.describe()
    return result
