import asyncio
import json
from pathlib import Path

from ..library.data import integer, require
from ..library.index import Binder
from ..runtime import installation, layout, programs
from ..runtime.fleet import capabilities, default_plan
from . import bench, profiling, server
from .program import add_commands as add_programs
from .program import provider as provider
from .program import provider_args
from .workers import workers


def program_files(parser):
    parser.add_argument("--programs", type=Path, help="directory of checked Rattle implementations")
    parser.add_argument("--programs-id", help="approved digest of programs.json")


def add_commands(cmds):
    add_programs(cmds)
    for name, help_text in [
        ("demo", "run a complete local request"),
        ("serve", "launch an EVOLVE deployment"),
        ("benchmark", "time verified plans against the same resident callable"),
    ]:
        p = cmds.add_parser(name, help=help_text)
        provider_args(p)
        program_files(p)
        if name in ("serve", "benchmark"):
            profiling.options(p)
            p.add_argument("--config", type=Path, help="load an EVOLVE deployment TOML file")
            p.add_argument(
                "--check-config",
                action="store_true",
                help="bind the deployment and report all candidate plans without serving",
            )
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
            help="bind local workers, authenticated endpoints and nested worker groups from JSON",
        )
        p.add_argument("--controller", help="check decisions with a trusted Rattle controller executable")
        p.add_argument("--controller-id", help="operator-approved digest of an external controller")
        p.add_argument("--max-requests", type=int, default=256)
        p.set_defaults(callback=run)
        if name == "serve":
            server.arguments(p)
        else:
            p.add_argument("--prompt", type=json.loads, default=[1, 2, 3] if name == "demo" else None)
            p.add_argument("--limit", type=int, default=8)
        if name == "benchmark":
            bench.arguments(p)


def _read_plan(path, catalog, context, providers, controller, private, *, measured=False, record=None):
    if record is None:
        require(path.stat().st_size <= 2**20, "Plan file too large")
        raw = json.loads(path.read_bytes())
    else:
        raw = record
    if measured:
        require(type(raw) is dict and "execution" in raw, "Supply a measured selection")
    search = Binder(catalog)
    locks = []
    expected = None
    regions = []
    match_pattern = None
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
        regions = raw.get("regions", [])
        if "match" in raw:
            match_pattern = tuple(raw["match"])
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
    pattern = match_pattern or tuple(op for c in selections for op in catalog.family(c.entry).pattern)
    plan = search.compose(pattern, selections, context=context).restrict(locks)
    plan = layout.recover(search, providers, plan, regions)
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
            instance_steps=[w.steps for w in fleet.instances] if hasattr(fleet, "instances") else [fleet.metrics["steps"]],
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
        from ..runtime.controller import resolve

        controller = resolve(args)
        if controller:
            controller = await resources.enter_async_context(controller)
        controller = await programs.enable(args, resources, controller)
        if getattr(args, "vary", None) is not None:
            from .sweep import sweep

            result = await sweep(args, catalog, controller, execute)
        else:
            if args.workers:
                providers = await workers(args, resources, catalog, controller)
            elif getattr(args, "config", None):
                from .sweep import startup

                providers = startup(args)
            else:
                providers = [provider(args) for _ in range(args.replicas)]
            result = await execute(args, catalog, providers, controller)
        if result is not None and controller:
            result["controller"] = dict(id=controller.id, checked=controller.checked)
        return result


async def execute(args, catalog, providers, controller):
    from .config import configure_control, deployment_choice, plans, start_service

    context = capabilities(providers, private=args.private_prefix)
    codec, frontend = server.binding(args, providers[0].contract)
    trial = None
    if getattr(args, "config", None):

        args.candidates = plans(args, catalog, context)
        plan = args.candidates[0]
        if args.plan:
            plan = _read_plan(
                args.plan,
                catalog,
                context,
                providers,
                controller,
                args.private_prefix,
                measured=True,
                record=getattr(args, "winner", None),
            )
            require(
                plan.id in {entry.id for entry in args.candidates},
                "Selected plan is outside the deployment grid",
            )
    elif getattr(args, "trial", None):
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
            plan = installation.refine(catalog, plan, context=context, providers=providers)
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
    fleet = start_service(catalog, providers, plan, args, controller)
    if getattr(args, "control_socket", None):
        require(hasattr(fleet, "instances"), "Live switching requires a staged Fleet plan")
        configure_control(fleet, catalog, args)
    if getattr(args, "training_handoff", False) and args.command == "serve":
        from ..providers.cuda import CudaAllocator
        from ..runtime.training import Handoff

        require(fleet.control, "Training handoff requires the private control socket")
        allocator = CudaAllocator()
        allocator.measure(providers)
        Handoff(fleet, allocator)
    if getattr(args, "check_config", False):
        require(args.config, "Supply --config")
        return dict(
            model=fleet.contract.model,
            snapshot=catalog.id,
            **deployment_choice(fleet),
            **(
                dict(program=args.selected_program, programs=args.bindings)
                if hasattr(args, "bindings")
                else {}
            ),
            candidates=[dict(id=p.id, **p.describe()) for p in args.candidates],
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
        from .observe import observe

        monitoring = observe(args, catalog, fleet, providers, controller)
        return await server.serve(args, fleet, pin, codec, frontend, monitoring)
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
