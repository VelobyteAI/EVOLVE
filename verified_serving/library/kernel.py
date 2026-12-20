"""Framework-owned meanings. Contributions can compose these but cannot install code."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from .data import frozen, identity, require, symbol
from .domain import Domain


@dataclass(frozen=True, slots=True)
class Primitive:
    """A provider promises the logical transition for each admitted setting.

    Requirements are occurrence facts and output guarantees are scoped to the
    next boundary. All controls are explicit in the installed artifact.
    """

    transition: str
    controls: Domain
    needs: frozenset[str] = frozenset()
    emits: frozenset[str] = frozenset()
    version: str = "1"
    internal: frozenset[str] = frozenset()

    def describe(self):
        return dict(
            transition=self.transition,
            controls=self.controls.describe(),
            needs=sorted(self.needs),
            emits=sorted(self.emits),
            version=self.version,
            internal=sorted(self.internal),
        )


@dataclass(frozen=True, slots=True)
class Basis:
    primitives: Mapping[str, Primitive]
    ambient: frozenset[str] = frozenset()
    exclusive: tuple[frozenset[str], ...] = ()
    id: str = field(init=False)

    def __post_init__(self):
        for key, op in self.primitives.items():
            symbol(key)
            symbol(op.transition)
            require(op.internal <= op.controls.parameters.keys(), "Unknown internal control")
            for name in op.needs | op.emits:
                symbol(name)
        object.__setattr__(self, "primitives", frozen(self.primitives))
        for fact in self.ambient:
            symbol(fact)
        require(
            self.ambient.isdisjoint(f for op in self.primitives.values() for f in op.emits),
            "Context facts cannot impersonate a local output",
        )
        require(
            all(len(group) > 1 and group <= self.ambient for group in self.exclusive),
            "Mutually exclusive facts must belong to the context",
        )
        for op in self.primitives.values():
            self.check_facts(op.needs)
        description = {name: op.describe() for name, op in self.primitives.items()}
        object.__setattr__(
            self,
            "id",
            identity(
                {
                    "schema": 1,
                    "operations": description,
                    "ambient": sorted(self.ambient),
                    "exclusive": sorted(sorted(group) for group in self.exclusive),
                }
            ),
        )

    def check_facts(self, facts):
        require(
            all(len(group & facts) <= 1 for group in self.exclusive), "Contradictory context requirements"
        )

    def primitive(self, key):
        require(key in self.primitives, f"Unknown protected implementation {key!r}")
        return self.primitives[key]


def _choices(*values):
    return dict(choices=list(values), default=values[0])


def serving():
    """The stock callable protocol. A model's cache representation stays opaque."""
    return Basis(
        {
            "assign": Primitive(
                "route",
                Domain.read({"policy": _choices("round_robin", "least_loaded", "affinity")}),
                emits=frozenset({"assigned"}),
            ),
            "prefix_route": Primitive(
                "route",
                Domain.read({"policy": _choices("least_loaded", "round_robin", "affinity")}),
                frozenset({"reusable"}),
                frozenset({"prefix-owner"}),
            ),
            "reuse": Primitive(
                "prefill",
                Domain.read(
                    {
                        "tokens": dict(min=1, max=1048576, default=512),
                        "mode": _choices("direct", "fused"),
                        "minimum": dict(min=1, max=131072, default=1),
                        "kib": dict(min=1, max=1048576, default=1024),
                        "entries": dict(min=1, max=4096, default=128),
                    },
                    [["lt", ["mul", 4, "$minimum"], ["mul", 1024, "$kib"]]],
                ),
                frozenset({"prefix-owner", "reusable"}),
                frozenset({"committed"}),
            ),
            "ingest": Primitive(
                "prefill",
                Domain.read(
                    {
                        "tokens": dict(min=1, max=1048576, default=512),
                        "mode": _choices("direct", "fused"),
                    }
                ),
                frozenset({"assigned"}),
                frozenset({"committed"}),
                internal=frozenset({"tokens", "mode"}),
            ),
            "keep": Primitive(
                "handoff", Domain.read({}), frozenset({"committed"}), frozenset({"resident"})
            ),
            "transfer": Primitive(
                "handoff",
                Domain.read({"codec": _choices("raw", "zlib")}),
                frozenset({"committed", "portable", "fleet"}),
                frozenset({"resident"}),
            ),
            "advance": Primitive(
                "decode",
                Domain.read({"quantum": dict(min=1, max=256, default=1)}),
                frozenset({"resident"}),
                frozenset({"stream"}),
            ),
        },
        frozenset({"fleet", "portable", "batch.one", "cpu", "cuda", "reusable"}),
        (frozenset({"cpu", "cuda"}),),
    )


PIPELINE = ("route", "prefill", "handoff", "decode")
