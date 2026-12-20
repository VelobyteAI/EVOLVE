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
    bound = []
    previous = None
    for op, parameters in trusted.calls:
        require(op in implementations, "Missing program implementation")
        item = implementations[op]
        rule = catalog.basis.primitive(op)
        require(item.version == rule.version, "Program revision disagrees with the operation")
        require(previous is None or previous == item.source, "Incompatible component boundary")
        previous = item.target
        require("@program" not in parameters, "Dynamic selection needs a checked execution bundle")
        revision = identity([catalog.basis.id, op, rule.version, dict(parameters)])
        bound.append((item, parameters, revision))
    steps = iter(
        Component.leaf(source=item.source, target=item.target, revision=revision, run=item.build(params))
        for item, params, revision in bound
    )
    pieces = []
    for choice in trusted.choices:
        family = catalog.family(choice.entry)
        pieces.append(link(*(next(steps) for _ in family.calls)))
    return link(*pieces)
