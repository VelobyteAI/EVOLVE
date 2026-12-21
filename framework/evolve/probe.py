import asyncio

from .library.data import identity, require
from .library.index import Binder
from .providers.reference import Reference
from .runtime.fleet import Fleet, capabilities, default_plan
from .runtime.trials import replace_region
from .vendor.predictors import PLAIN

PROMPT = (21, 17, 4, 21, 17, 4, 21, 17, 4)
LIMIT = 9


def _target():
    state = 0
    for token in PROMPT:
        state = (33 * state + token + 17) % 256
    answer = []
    for _ in range(LIMIT):
        token = (state * 17 + 11) % 256
        answer.append(token)
        state = (state * 33 + token + 17) % 256
    return tuple(answer)


async def _run(catalog, providers, plan, controller):
    expected = _target()
    async with Fleet(
        catalog, providers, plan, private=True, max_requests=2, controller=controller
    ) as fleet:
        result, shorter = await asyncio.gather(
            fleet.generate(PROMPT, limit=LIMIT),
            fleet.generate(PROMPT, limit=LIMIT, stop={expected[0]}),
        )
        repeated = await fleet.generate(PROMPT, limit=LIMIT)
        require(
            expected == result == repeated and shorter == expected[:1],
            "Reference tokens or stop boundary disagree with the serial target",
        )
    require(all(not p.live for p in providers), "Reference state leak")
    return dict(plan=plan.id, output=identity(result), calls=sum(i.steps for i in fleet.instances))


async def _run_program(catalog, providers, choice, plan_id, controller):
    expected = _target()
    async with Fleet.host(
        catalog, providers, choice, private=True, max_requests=2, controller=controller
    ) as host:
        result, shorter = await asyncio.gather(
            host.generate(PROMPT, limit=LIMIT),
            host.generate(PROMPT, limit=LIMIT, stop={expected[0]}),
        )
        repeated = await host.generate(PROMPT, limit=LIMIT)
        require(
            expected == result == repeated and shorter == expected[:1],
            "Reference tokens or stop boundary disagree with the serial target",
        )
    require(all(not p.live for p in providers), "Reference state leak")
    return dict(plan=plan_id, output=identity(result), calls=host.metrics["steps"])


def scenario(conditions):
    platforms = {item.removeprefix("device.") for item in conditions if item.startswith("device.")}
    require(len(platforms) <= 1, "Conflicting device conditions")
    platform = next(iter(platforms), "cpu")
    replicas = [Reference(capacity=1, drafter=name) for name in PLAIN[:2]]
    if platform != "cpu":
        for item in replicas:
            item.device = platform + ":simulation"
    return replicas, platform


async def _exercise(catalog, keys, controller=None):
    binder = Binder(catalog)
    rows = []
    for key in sorted(keys):
        edge = catalog.relations.get(key)
        entries = (edge.left, edge.right) if edge else (key,)
        for entry in entries:
            family = catalog.family(entry)
            scope = (edge.when if edge else frozenset()) | family.needs
            providers, platform = scenario(scope)
            context = capabilities(providers, private=True)
            if family.program:
                require(
                    family.pattern == ("serve",) and family.program.mode == "reactive",
                    "Program constructions require a reactive serve entry for reference probing",
                )
                points = [{}]
                witnesses = catalog.get(entry).get("witnesses") or {}
                for pair in witnesses.values():
                    for point in pair:
                        if point not in points:
                            points.append(point)
                for point in points:
                    choice = binder.choice(entry, point)
                    plan = binder.compose(family.pattern, [choice], context=context)
                    original = family.bind(point)
                    require(
                        original == [dict(op=op, args=dict(args)) for op, args in plan.calls],
                        "Historical binding did not preserve the selected calls",
                    )
                    sample = await _run_program(catalog, providers, choice, plan.id, controller)
                    rows.append(
                        dict(
                            record=key,
                            family=entry,
                            binding=identity(original),
                            cpu=sample,
                            modeled_device=platform,
                            physical_target="cpu",
                        )
                    )
                continue
            private = "prefix-owner" in family.needs | family.emits
            initial = default_plan(catalog, context=context, reuse=private)
            witness = catalog.get(entry).get("trial")
            points = [{}]
            if witness and witness["parameters"]:
                points.append(witness["parameters"])
            for point in points:
                plan = replace_region(binder, initial, entry, point, context)
                start = catalog.basis.entry.index(family.pattern[0])
                region = plan.calls[start : start + len(family.pattern)]
                original = family.bind(point)
                require(
                    original == [dict(op=op, args=dict(args)) for op, args in region],
                    "Historical binding did not preserve the selected calls",
                )
                sample = await _run(catalog, providers, plan, controller)
                rows.append(
                    dict(
                        record=key,
                        family=entry,
                        binding=identity(original),
                        cpu=sample,
                        modeled_device=platform,
                        physical_target="cpu",
                    )
                )
    return dict(prompt=identity(PROMPT), tokens=LIMIT, samples=rows)


async def _checked(catalog, keys, table, built=None):
    from contextlib import AsyncExitStack
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .formal.rattle import compile_set, controller_kit
    from .runtime.controller import Rattle
    from .runtime.programs import Programs

    async with AsyncExitStack() as stack:
        policy = None
        path, expected, kit = controller_kit()
        if path:
            policy = Rattle(path)
            require(policy.id == expected, "Unapproved controller")
            policy = await stack.enter_async_context(policy)
        elif kit:
            raise ValueError("Missing proof controller")
        engine = policy
        if table:
            if built is None:
                folder = Path(stack.enter_context(TemporaryDirectory())) / "programs"
                release_id = identity(compile_set(table, folder))
            else:
                folder, release_id = built
            engine = await stack.enter_async_context(Programs(folder, release_id, policy=policy))
            require(engine.channels.keys() == table.keys(), "Wrong decision program set")
            for program, _ in table.values():
                engine.authorize(program)
            await engine.exercise()
            before = {key: c.used for key, c in engine.channels.items()}
        row = await _exercise(catalog, keys, engine)
        if table:
            counts = {key: c.used - before[key] for key, c in engine.channels.items()}
            row["programs"] = dict(
                release=release_id,
                witnesses=sum(before.values()),
                executions=sum(counts.values()),
                by_program={k: dict(witnesses=before[k], executions=v) for k, v in counts.items()},
            )
        if policy:
            row["controller"] = dict(id=policy.id, checked=policy.checked, kit=kit)
        return row


def exercise(catalog, keys):
    from .formal.rattle import programs

    keys = tuple(keys)
    return asyncio.run(_checked(catalog, keys, programs(catalog, keys)))


def verified(catalog, *, keys=None, admission=None, output=None):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .formal.check import check
    from .formal.rattle import programs

    selected = None if keys is None else tuple(keys)
    with TemporaryDirectory() as tmp:
        root = Path(output) if output is not None else Path(tmp) / "proof"
        proof = check(catalog, keys=selected, output=root, machine=True, admission=admission)
        checked = proof["checked"]
        built = (root / "rattle", proof.get("programs_id"))
        report = asyncio.run(_checked(catalog, checked, programs(catalog, checked), built))
        if admission is not None:
            from .formal.attest import execution

            execution(proof, report)
        return proof, report
