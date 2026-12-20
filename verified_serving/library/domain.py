"""Search and realization share the same typed domains, guards, and defaults."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import prod

from .data import BudgetExceeded, fields, frozen, integer, require, symbol
from .expr import Expr, expression, literal, operation
from .narrow import propagate


@dataclass(frozen=True, slots=True)
class Parameter:
    values: tuple | range
    default: int | str | bool

    @classmethod
    def read(cls, spec):
        require(type(spec) is dict, "Invalid parameter declaration")
        if "choices" in spec:
            fields(spec, ("choices", "default"))
            xs = spec["choices"]
            require(type(xs) is list and 1 <= len(xs) <= 256, "Invalid choices")
            for x in xs:
                require(type(x) in (bool, int, str) and type(x) is type(xs[0]), "Mixed choices")
                if type(x) is str:
                    symbol(x)
                elif type(x) is int:
                    integer(x)
            require(len(set(xs)) == len(xs), "Duplicate choice")
            values = tuple(xs)
        else:
            fields(spec, ("min", "max", "default"), ("step",))
            lo, hi = integer(spec["min"]), integer(spec["max"])
            step = integer(spec.get("step", 1), minimum=1)
            require(lo <= hi, "Empty range")
            values = range(lo, hi + 1, step)
        param = cls(values, spec["default"])
        require(param.allows(param.default), "Parameter default outside domain")
        return param

    @property
    def kind(self):
        return type(self.values[0])

    @property
    def bounds(self):
        if isinstance(self.values, range):
            return self.values[0], self.values[-1]
        return min(self.values), max(self.values)

    def allows(self, x):
        return type(x) is self.kind and x in self.values

    def describe(self):
        if isinstance(self.values, range):
            return dict(
                min=self.values[0], max=self.values[-1], step=self.values.step, default=self.default
            )
        return dict(choices=list(self.values), default=self.default)

    def covers(self, expr: Expr, params):
        if expr.kind is not self.kind:
            return False
        if expr.op == "literal":
            return self.allows(expr.args[0])
        if expr.op == "get":
            values = params[expr.args[0]].values
            if values == self.values:
                return True
            if len(values) <= 256:
                return all(self.allows(x) for x in values)
            if isinstance(self.values, range):
                return (
                    self.allows(values[0])
                    and self.allows(values[-1])
                    and values.step % self.values.step == 0
                )
        if isinstance(self.values, range) and self.values.step == 1:
            a, b = expr.bounds(params)
            return self.allows(a) and self.allows(b)
        return False


@dataclass(frozen=True, slots=True)
class Domain:
    parameters: Mapping[str, Parameter]
    conditions: tuple[Expr, ...]

    @classmethod
    def read(cls, specs, constraints=None):
        require(type(specs) is dict and len(specs) <= 24, "Expected at most 24 parameters")
        params = {symbol(name): Parameter.read(spec) for name, spec in sorted(specs.items())}
        constraints = [] if constraints is None else constraints
        require(type(constraints) is list and len(constraints) <= 24, "Invalid constraints")
        conditions = tuple(expression(x, params) for x in constraints)
        require(all(test.kind is bool for test in conditions), "Expected Boolean constraints")
        result = cls(frozen(params), conditions)
        result.bind()
        return result

    @property
    def size_bound(self):
        return prod(len(p.values) for p in self.parameters.values())

    def describe(self):
        return dict(
            parameters={name: p.describe() for name, p in self.parameters.items()},
            where=[test.encode() for test in self.conditions],
        )

    def partial(self, point):
        require(isinstance(point, Mapping), "Expected parameter bindings")
        for k, v in point.items():
            require(k in self.parameters, f"Undeclared parameter {k!r}")
            require(self.parameters[k].allows(v), f"Out of domain: {k}={v!r}")

    def bind(self, point=None):
        point = {} if point is None else point
        self.partial(point)
        values = {k: point.get(k, p.default) for k, p in self.parameters.items()}
        require(all(test.value(values) for test in self.conditions), "Joint constraint failed")
        return values

    def restrict(self, defaults, equations):
        """Keep constraints and add checked coordinate locks without reparsing declarations."""
        point = self.bind(defaults)
        parameters = {k: Parameter(p.values, point[k]) for k, p in self.parameters.items()}
        tests = tuple(operation("eq", (term, literal(value))) for term, value in equations)
        result = Domain(frozen(parameters), self.conditions + tests)
        result.bind()
        return result

    def points(self, locks=None, *, budget=10000, equations=(), charge=None):
        """Lazy enumeration. Avoid materializing ranges, even for the first result."""
        point = {} if locks is None else dict(locks)
        self.partial(point)
        require(type(budget) is int and budget > 0, "Invalid search budget")
        conditions = self.conditions + tuple(
            operation("eq", (term, literal(value))) for term, value in equations
        )
        if not propagate(self.parameters, conditions, point):
            return
        keys = sorted(
            self.parameters.keys() - point.keys(), key=lambda k: (len(self.parameters[k].values), k)
        )
        levels = [[] for _ in range(len(keys) + 1)]
        for test in conditions:
            levels[max((i + 1 for i, k in enumerate(keys) if k in test.variables), default=0)].append(test)

        def visit(depth):
            nonlocal budget
            if any(not test.value(point) for test in levels[depth]):
                return
            if depth == len(keys):
                yield dict(point)
                return
            k = keys[depth]
            for x in self.parameters[k].values:
                if budget == 0:
                    raise BudgetExceeded("Search budget exhausted")
                budget -= 1
                if charge is not None:
                    charge()
                point[k] = x
                yield from visit(depth + 1)
            del point[k]

        yield from visit(0)


def translate(mapping, point):
    return {name: term.value(point) for name, term in mapping.items()}
