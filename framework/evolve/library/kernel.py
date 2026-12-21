from collections.abc import Mapping
from dataclasses import asdict, dataclass, field

from .data import frozen, identity, integer, names, require, symbol
from .domain import Domain

SCALAR_TYPES = frozenset({"int", "bool", "symbol", "bytes", "unit"})
EFFECTS = frozenset({"pure", "read", "step", "commit", "release", "wait"})


def _has_handle(spec):
    if isinstance(spec, str):
        return False
    tag = spec[0]
    if tag == "handle":
        return True
    if tag in ("option", "list", "move"):
        return _has_handle(spec[1])
    if tag == "map":
        return _has_handle(spec[2])
    return any(_has_handle(v) for v in spec[1].values())


def valid_type(spec, *, allow_move=False, depth=0):
    require(depth <= 12, "Type nesting too deep")
    if isinstance(spec, str):
        require(spec in SCALAR_TYPES, f"Unknown type {spec!r}")
        return spec
    require(type(spec) is list and len(spec) >= 2, "Invalid compound type")
    tag = spec[0]
    if tag == "handle":
        require(len(spec) == 2, "Invalid handle type")
        return ["handle", symbol(spec[1])]
    if tag == "move":
        require(allow_move and len(spec) == 2, "Invalid move annotation")
        inner = valid_type(spec[1], allow_move=False, depth=depth + 1)
        require(_has_handle(inner), "Only linear handle values can be moved")
        return ["move", inner]
    if tag in ("option", "list"):
        require(len(spec) == 2, f"Invalid {tag} type")
        return [tag, valid_type(spec[1], allow_move=allow_move, depth=depth + 1)]
    if tag == "map":
        require(len(spec) == 3 and spec[1] in ("int", "symbol"), "Map requires int or symbol keys")
        return ["map", spec[1], valid_type(spec[2], allow_move=allow_move, depth=depth + 1)]
    if tag == "record":
        require(len(spec) == 2 and type(spec[1]) is dict and len(spec[1]) <= 32, "Invalid record type")
        fields_spec = {
            symbol(k): valid_type(v, allow_move=allow_move, depth=depth + 1)
            for k, v in sorted(spec[1].items())
        }
        return ["record", fields_spec]
    raise ValueError(f"Unknown type constructor {tag!r}")


@dataclass(frozen=True, slots=True)
class Capability:
    inputs: tuple[tuple[str, object], ...]
    output: object
    effect: str = "pure"

    def __post_init__(self):
        require(self.effect in EFFECTS, f"Unknown capability effect {self.effect!r}")
        require(type(self.inputs) is tuple and len(self.inputs) <= 16, "Invalid capability inputs")
        names([k for k, _ in self.inputs], limit=16)
        checked = tuple((symbol(k), valid_type(v, allow_move=True)) for k, v in self.inputs)
        object.__setattr__(self, "inputs", checked)
        object.__setattr__(self, "output", valid_type(self.output, allow_move=False))

    def describe(self):
        return dict(
            inputs=[[k, v] for k, v in self.inputs],
            output=self.output,
            effect=self.effect,
        )


@dataclass(frozen=True, slots=True)
class Decision:
    rank_limit: int = 0
    budget: str | None = None
    single: tuple[str, str] | None = None
    singleton: str | None = None

    def check(self, controls, ambient):
        integer(self.rank_limit, minimum=0, maximum=65536)
        require(bool(self.rank_limit) != (self.budget is not None), "Expected one decision boundary")
        if self.budget is not None:
            require(self.budget in controls, "Missing decision bound")
            require(
                all(
                    type(v) is int and v > 0
                    for v in (controls[self.budget].values[0], controls[self.budget].values[-1])
                ),
                "Expected positive bounds",
            )
        if self.single is not None:
            key, value = self.single
            require(key in controls and value in controls[key].values, "Unknown singleton guard")
        require(self.singleton is None or self.singleton in ambient, "Unknown singleton context")


@dataclass(frozen=True, slots=True)
class Primitive:
    transition: str
    controls: Domain
    needs: frozenset[str] = frozenset()
    emits: frozenset[str] = frozenset()
    version: str = "1"
    internal: frozenset[str] = frozenset()

    decision: Decision | None = None
    capability: Capability | None = None

    def describe(self):
        data = dict(
            transition=self.transition,
            decision=asdict(self.decision) if self.decision else None,
            controls=self.controls.describe(),
            needs=sorted(self.needs),
            emits=sorted(self.emits),
            version=self.version,
            internal=sorted(self.internal),
        )
        if self.capability is not None:
            data["capability"] = self.capability.describe()
        return data


@dataclass(frozen=True, slots=True)
class Basis:
    primitives: Mapping[str, Primitive]
    ambient: frozenset[str] = frozenset()
    exclusive: tuple[frozenset[str], ...] = ()
    entry: tuple[str, ...] = ()
    axes: frozenset[str] = frozenset()
    id: str = field(init=False)

    def __post_init__(self):
        for axis in self.axes:
            require("." not in symbol(axis), "An ambient axis uses one name")
        for key, op in self.primitives.items():
            symbol(key)
            symbol(op.transition)
            if op.decision:
                op.decision.check(op.controls.parameters, self.ambient)
            require(op.internal <= op.controls.parameters.keys(), "Unknown internal control")
            for name in op.needs | op.emits:
                symbol(name)
        require(
            type(self.entry) is tuple
            and len(self.entry) <= 4096
            and set(self.entry) <= {p.transition for p in self.primitives.values()},
            "Entry contains an unbound transition",
        )
        object.__setattr__(self, "primitives", frozen(self.primitives))
        for fact in self.ambient:
            symbol(fact)
        require(
            not self.environment(f for op in self.primitives.values() for f in op.emits),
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
                    "schema": 2,
                    "entry": self.entry,
                    "operations": description,
                    "ambient": sorted(self.ambient),
                    "axes": sorted(self.axes),
                    "exclusive": sorted(sorted(group) for group in self.exclusive),
                }
            ),
        )

    def environment(self, facts):
        ambient = set()
        for fact in facts:
            prefix, sep, value = symbol(fact).partition(".")
            if sep and prefix in self.axes:
                symbol(value)
                ambient.add(fact)
            elif fact in self.ambient:
                ambient.add(fact)
        return frozenset(ambient)

    def check_facts(self, facts):
        for axis in self.axes:
            require(
                sum(item.startswith(axis + ".") for item in facts) <= 1,
                "Contradictory context requirements",
            )
        require(
            all(len(group & facts) <= 1 for group in self.exclusive), "Contradictory context requirements"
        )

    def primitive(self, key):
        require(key in self.primitives, f"Unknown protected implementation {key!r}")
        return self.primitives[key]
