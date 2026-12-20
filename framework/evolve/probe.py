import asyncio

from .library import PIPELINE, serving
from .library.data import identity, require
from .library.index import Binder
from .providers.reference import Reference
from .runtime.fleet import Fleet, capabilities, default_plan
from .runtime.trials import replace_region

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


async def _exercise(catalog, keys, controller=None):
    require(catalog.basis.id == serving().id, "Reference test requires the stock serving basis")
    providers = [Reference(capacity=1, drafter="repeat"), Reference(capacity=1, drafter="suffix")]
    cpu = capabilities(providers, private=True)
    binder = Binder(catalog)
    rows = []
    for key in sorted(keys):
        edge = catalog.relations.get(key)
        entries = (edge.left, edge.right) if edge else (key,)
        for entry in entries:
            family = catalog.family(entry)
            scope = (edge.when if edge else frozenset()) | family.needs
            context = (cpu - {"cpu"}) | {"cuda"} if "cuda" in scope else cpu
            private = "prefix-owner" in family.needs | family.emits
            initial = default_plan(catalog, context=context, reuse=private)
            witness = catalog.get(entry).get("trial")
            points = [{}]
            if witness and witness["parameters"]:
                points.append(witness["parameters"])
            for point in points:
                plan = replace_region(binder, initial, entry, point, context)
                start = PIPELINE.index(family.pattern[0])
                region = plan.calls[start : start + len(family.pattern)]
                original = family.bind(point)
                require(
                    original == [dict(op=op, args=dict(args)) for op, args in region],
                    "Historical binding did not preserve the selected calls",
                )
                sample = None if "cuda" in scope else await _run(catalog, providers, plan, controller)
                rows.append(dict(record=key, family=entry, binding=identity(original), cpu=sample))
    return dict(prompt=identity(PROMPT), tokens=LIMIT, samples=rows)


async def _checked(catalog, keys, table):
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
            folder = Path(stack.enter_context(TemporaryDirectory())) / "programs"
            release = compile_set(table, folder)
            engine = await stack.enter_async_context(Programs(folder, identity(release), policy=policy))
            await engine.exercise()
            before = sum(c.used for c in engine.channels.values())
        row = await _exercise(catalog, keys, engine)
        if table:
            actual = sum(c.used for c in engine.channels.values()) - before
            row["programs"] = dict(release=identity(release), witnesses=before, executions=actual)
        if policy:
            row["controller"] = dict(id=policy.id, checked=policy.checked, kit=kit)
        return row


def exercise(catalog, keys):
    from .formal.rattle import programs

    keys = tuple(keys)
    return asyncio.run(_checked(catalog, keys, programs(catalog, keys)))
