from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Generic, TypeVar

from ..library.data import identity, require

A = TypeVar("A")
B = TypeVar("B")
C = TypeVar("C")


def descriptor(value):
    require(
        isinstance(value, str) and 0 < len(value) <= 512 and value.isprintable(),
        "Expected a stable interface reference",
    )
    return value


@dataclass(frozen=True, slots=True)
class Component(Generic[A, B]):
    source: str
    target: str
    revision: str
    run: Callable[[A], Awaitable[B]] = field(repr=False, compare=False)
    children: tuple[Component, ...] = ()
    id: str = field(init=False)

    def __post_init__(self):
        require(callable(self.run), "No executable binding")
        for name in (self.source, self.target, self.revision):
            descriptor(name)
        object.__setattr__(
            self, "id", identity([self.source, self.target, self.revision, [p.id for p in self.children]])
        )

    @classmethod
    def leaf(
        cls, *, source: str, target: str, revision: str, run: Callable[[A], Awaitable[B]]
    ) -> Component[A, B]:
        return cls(source, target, revision, run)

    def __call__(self, value: A) -> Awaitable[B]:
        return self.run(value)

    def then(self, other: Component[B, C]) -> Component[A, C]:
        return link(self, other)


def link(*regions: Component) -> Component:
    require(bool(regions), "An empty implementation cannot establish progress")
    if len(regions) == 1:
        return regions[0]
    for before, after in pairwise(regions):
        require(before.target == after.source, "Incompatible component boundary")

    async def invoke(value):
        for part in regions:
            value = await part(value)
        return value

    return Component(regions[0].source, regions[-1].target, "composition.v1", invoke, regions)
