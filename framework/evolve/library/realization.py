from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ..architecture.composition import Component, link
from .data import identity, require
from .index import Binder


@dataclass(frozen=True, slots=True)
class Implementation:
    source: str
    target: str
    version: str
    build: Callable[[Mapping], Callable]


def realize(catalog, plan, implementations, *, context=(), incoming=()):
    require(not plan.regions, "Bind each nested deployment at its own boundary")
    trusted = (
        Binder(catalog)
        .compose(plan.program, plan.choices, context=context, incoming=incoming)
        .restrict(plan.locks)
    )
    require(plan.snapshot == catalog.id and trusted.id == plan.id, "Stale or unbound implementation")
    calls = iter(trusted.calls)
    pieces = []
    for choice in trusted.choices:
        family = catalog.family(choice.entry)
        if family.program:
            for _ in family.calls:
                next(calls)
            pieces.append(_operation(catalog, choice, implementations))
            continue
        parts = []
        for _ in family.calls:
            op, parameters = next(calls)
            require(op in implementations, "Missing program implementation")
            item = implementations[op]
            rule = catalog.basis.primitive(op)
            require(item.version == rule.version, "Program revision disagrees with the operation")
            require("@program" not in parameters, "Dynamic selection needs a checked execution bundle")
            revision = identity([catalog.basis.id, op, rule.version, dict(parameters)])
            parts.append(
                Component.leaf(
                    source=item.source, target=item.target, revision=revision, run=item.build(parameters)
                )
            )
        pieces.append(link(*parts))
    return link(*pieces)


def _operation(catalog, choice, implementations):
    machine = catalog.machine(choice)
    require(machine.program.mode == "batch", "Reactive programs require a runtime host")
    used = machine.program.summary.used_caps
    require(used <= implementations.keys(), "Missing capability implementations")
    handlers = {k: implementations[k] for k in used}
    contract = getattr(catalog, "contract", None)
    active_basis = contract(machine.family) if contract else catalog.basis

    async def step(row):
        return await machine.run(row, active_basis, handlers)

    return Component.leaf(
        source=identity(["record", dict(machine.program.inputs)]),
        target=identity(machine.program.output),
        revision=identity(choice.describe()),
        run=step,
    )
