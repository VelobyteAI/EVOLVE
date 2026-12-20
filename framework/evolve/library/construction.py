from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from . import algorithm, checks
from .data import fields, frozen, identity, names, reference, require, symbol
from .domain import Domain, translate
from .expr import Expr, expression
from .kernel import Decision

MAX_CALLS = 32
MAX_TERMS = 2048


@dataclass(frozen=True, slots=True)
class Call:
    op: str
    args: Mapping[str, Expr]
    algorithm: algorithm.Algorithm | None = None
    decision: Decision | None = None

    def concrete(self, point):
        return {"op": self.op, "args": translate(self.args, point)}


@dataclass(frozen=True, slots=True)
class Family:
    id: str
    name: str
    pattern: tuple[str, ...]
    domain: Domain
    calls: tuple[Call, ...]
    needs: frozenset[str]
    emits: frozenset[str]
    dependencies: tuple[str, ...]
    signature: str

    def bind(self, parameters=None):
        point = self.domain.bind(parameters)
        return [c.concrete(point) for c in self.calls]

    def describe(self):
        return dict(
            id=self.id,
            name=self.name,
            match=list(self.pattern),
            requires=sorted(self.needs),
            produces=sorted(self.emits),
            programs=[
                dict(step=i, **c.algorithm.describe()) for i, c in enumerate(self.calls) if c.algorithm
            ],
            **self.domain.describe(),
        )

    def coordinates(self):
        return {(i, k): v for i, call in enumerate(self.calls) for k, v in call.args.items()}


def complexity(term):
    if term.op in ("literal", "get"):
        return 1
    return 1 + sum(complexity(a) for a in term.args)


def bindings(source, target, args):
    fields(args, target.parameters)
    values = {k: expression(v, source.parameters) for k, v in args.items()}
    checks.inclusion(source, target, values)
    return frozen(values)


def _inline(child, args):
    sizes = {k: complexity(v) for k, v in args.items()}

    def size(expr):
        if expr.op == "get":
            return sizes[expr.args[0]]
        if expr.op == "literal":
            return 1
        return 1 + sum(size(a) for a in expr.args)

    require(
        sum(size(v) for v in child.coordinates().values()) <= MAX_TERMS, "Composed expression too large"
    )
    for c in child.calls:
        yield Call(
            c.op, frozen({k: v.substitute(args) for k, v in c.args.items()}), c.algorithm, c.decision
        )


def read_family(key, raw, basis, previous):
    fields(
        raw, ("kind", "name", "match", "plan"), ("parameters", "where", "requires", "witnesses", "trial")
    )
    name = symbol(raw["name"])
    pattern = names(raw["match"], MAX_CALLS, unique=False)
    domain = Domain.read(raw.get("parameters", {}), raw.get("where", []))
    plan = raw["plan"]
    require(type(plan) is list and 0 < len(plan) <= MAX_CALLS, "Invalid plan length")
    needs = set(names(raw.get("requires", [])))
    require(needs == basis.environment(needs), "Unknown context requirement")
    needs_at_input = set()
    last = frozenset()
    dependencies, calls = [], []
    for step in plan:
        require(type(step) is dict, "Invalid step")
        if "use" in step:
            fields(step, ("use", "args"))
            ref = reference(step["use"])
            require(ref in previous, "Missing construction")
            child = previous[ref]
            args = bindings(domain, child.domain, step["args"])
            dependencies.append(ref)
            nested = list(_inline(child, args))
            requires = child.needs
            emits = child.emits
        else:
            fields(step, ("op", "args"), ("rattle",))
            op = symbol(step["op"])
            kernel = basis.primitive(op)
            args = bindings(domain, kernel.controls, step["args"])
            program, args = algorithm.read(step, domain, args, kernel.decision)
            nested = [Call(op, args, program, kernel.decision)]
            requires = kernel.needs
            emits = kernel.emits
        if not calls:
            needs_at_input.update(requires)
        else:
            require(
                requires <= last | basis.environment(requires),
                "Producer does not establish a required local fact",
            )
            needs.update(requires - last)
        last = emits
        calls.extend(nested)
        require(len(calls) <= MAX_CALLS, "Too many expanded steps")
    needs.update(needs_at_input)
    basis.check_facts(needs)
    require(
        tuple(basis.primitive(c.op).transition for c in calls) == pattern,
        "Implementation does not realize the declared transitions in order",
    )
    terms = [t for c in calls for t in c.args.values()]
    require(sum(map(complexity, terms)) <= MAX_TERMS, "Too many expression terms")
    checks.distinct_witness(domain, terms, raw.get("witnesses", {}))
    signature = identity(
        dict(
            domain=domain.describe(),
            needs=sorted(needs),
            steps=[(c.op, {k: v.encode() for k, v in c.args.items()}) for c in calls],
            components=dependencies,
        )
    )
    return Family(
        key, name, pattern, domain, tuple(calls), frozenset(needs), last, tuple(dependencies), signature
    )
