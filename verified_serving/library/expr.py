"""Small total binding expressions. User source never runs during discovery."""

from dataclasses import dataclass
from operator import add, eq, floordiv, le, lt, mod, mul, ne, sub

from .data import MAX_NUMBER, Invalid, require, symbol

_MATH = {"add": add, "sub": sub, "mul": mul, "div": floordiv, "mod": mod, "max": max, "min": min}
_COMPARE = {"le": le, "lt": lt, "eq": eq, "ne": ne}
_LOGIC = {"all": all, "any": any}


@dataclass(frozen=True, slots=True)
class Expr:
    op: str
    kind: type
    args: tuple
    variables: frozenset

    def value(self, point):
        if self.op == "literal":
            return self.args[0]
        if self.op == "get":
            return point[self.args[0]]
        if self.op == "if":
            test, good, bad = self.args
            return (good if test.value(point) else bad).value(point)
        values = (arg.value(point) for arg in self.args)
        if self.op in _LOGIC:
            return _LOGIC[self.op](values)
        if self.op in _COMPARE:
            return _COMPARE[self.op](*values)
        return _MATH[self.op](*values)

    def encode(self):
        if self.op == "literal":
            return self.args[0]
        if self.op == "get":
            return "$" + self.args[0]
        return [self.op, *(child.encode() for child in self.args)]

    def substitute(self, bindings):
        if self.op == "get":
            return bindings[self.args[0]]
        if self.op == "literal":
            return self
        return operation(self.op, tuple(c.substitute(bindings) for c in self.args))

    def bounds(self, parameters):
        """Conservative intervals for proving integer bounds without enumeration."""
        if self.op == "literal":
            return self.args[0], self.args[0]
        if self.op == "get":
            return parameters[self.args[0]].bounds
        if self.op == "if":
            (a, b), (c, d) = (arg.bounds(parameters) for arg in self.args[1:])
            return min(a, c), max(b, d)
        (a, b), (c, d) = (arg.bounds(parameters) for arg in self.args)
        if self.op == "mod":
            return 0, d - 1
        f = _MATH[self.op]
        values = (f(a, c), f(a, d), f(b, c), f(b, d))
        return min(values), max(values)


def literal(value):
    require(type(value) in (bool, int, str), "Expected scalar expression")
    if type(value) is int:
        require(abs(value) <= MAX_NUMBER, "Literal outside portable range")
    if type(value) is str:
        symbol(value)
    return Expr("literal", type(value), (value,), frozenset())


def operation(op, args):
    require(type(op) is str, "Expected operator")
    kinds = tuple(child.kind for child in args)
    if op in _MATH:
        require(kinds == (int, int), f"{op} requires two integers")
        if op in ("div", "mod"):
            require(args[1].op == "literal" and args[1].args[0] > 0, "Divisor must be a positive constant")
        if op == "mul":
            require(any(a.op == "literal" for a in args), "Multiply by a constant only")
        kind = int
    elif op in _COMPARE:
        require(len(args) == 2 and kinds[0] == kinds[1], "Mismatched comparison")
        require(op in ("eq", "ne") or kinds[0] is int, "Only integers are ordered")
        kind = bool
    elif op in _LOGIC:
        require(1 <= len(args) <= 8 and all(k is bool for k in kinds), "Expected a list of conditions")
        kind = bool
    elif op == "if":
        require(len(args) == 3 and kinds[0] is bool and kinds[1] == kinds[2], "Invalid conditional")
        kind = kinds[1]
    else:
        raise Invalid(f"Unknown operator {op!r}")
    variables = frozenset().union(*(arg.variables for arg in args))
    node = Expr(op, kind, args, variables)
    return node if variables else literal(node.value({}))


def expression(raw, parameters):
    if type(raw) is list:
        require(2 <= len(raw) <= 9, "Invalid expression length")
        return operation(raw[0], tuple(expression(value, parameters) for value in raw[1:]))
    if type(raw) is str and raw.startswith("$"):
        name = raw[1:]
        require(name in parameters, f"Unknown parameter {name!r}")
        return Expr("get", parameters[name].kind, (name,), frozenset({name}))
    return literal(raw)
