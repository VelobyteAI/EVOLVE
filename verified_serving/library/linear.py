"""Sufficient integer checks for large parameter grids.

Write each parameter as start + stride * index. A finite choice set can
have holes. Treating the whole grid as available is conservative. These
checks accelerate local admission. The independent Lean statements still
use the original terms, membership conditions and mapped arguments.
"""

from dataclasses import dataclass
from math import gcd


def grid(parameter):
    xs = parameter.values
    if isinstance(xs, range):
        return xs.start, xs.step, len(xs) - 1
    lo, hi = parameter.bounds
    step = gcd(*(x - lo for x in xs)) or 1
    return lo, step, (hi - lo) // step


@dataclass(frozen=True, slots=True)
class Form:
    base: int
    terms: dict

    def scale(self, factor):
        return Form(self.base * factor, {k: c * factor for k, c in self.terms.items() if c * factor})

    def minus(self, other):
        values = self.terms.copy()
        for key, coeff in other.terms.items():
            values[key] = values.get(key, 0) - coeff
            if not values[key]:
                del values[key]
        return Form(self.base - other.base, values)

    def upper(self, params, assumptions):
        result = self.base + sum(c * grid(params[k])[2] for k, c in self.terms.items() if c > 0)
        # If an existing constraint states c*x + b <= 0, the same
        # linear part plus a different offset is at most that difference.
        for fact in assumptions:
            if fact.terms == self.terms:
                result = min(result, self.base - fact.base)
        return result


def normalize(term, params, point=None):
    if term.kind is not int:
        return None
    if term.op == "literal":
        return Form(term.args[0], {})
    if term.op == "get":
        key = term.args[0]
        if point is not None and key in point:
            return Form(point[key], {})
        start, step, last = grid(params[key])
        return Form(start, {key: step} if last else {})
    if term.op not in ("add", "sub", "mul", "div", "mod"):
        return None
    a, b = [normalize(child, params, point) for child in term.args]
    if a is None or b is None:
        return None
    if term.op == "add":
        return a.minus(b.scale(-1))
    if term.op == "sub":
        return a.minus(b)
    if term.op == "mul":
        return a.scale(b.base) if not b.terms else b.scale(a.base) if not a.terms else None
    if b.terms or b.base <= 0 or any(c % b.base for c in a.terms.values()):
        return None
    if term.op == "mod":
        return Form(a.base % b.base, {})
    return Form(a.base // b.base, {k: c // b.base for k, c in a.terms.items()})


def inequalities(test, params):
    if test.op not in ("le", "lt", "eq"):
        return ()
    a, b = (normalize(t, params) for t in test.args)
    if a is None or b is None:
        return ()
    diff = a.minus(b)
    if test.op == "eq":
        return diff, diff.scale(-1)
    if test.op == "lt":
        return (Form(diff.base + 1, diff.terms),)
    return (diff,)


def guards(domain):
    return [bound for test in domain.conditions for bound in inequalities(test, domain.parameters)]


def entails(domain, conditions, test):
    if test in domain.conditions or (test.op == "literal" and test.args[0] is True):
        return True
    checks = inequalities(test, domain.parameters)
    return bool(checks) and all(f.upper(domain.parameters, conditions) <= 0 for f in checks)


def covers(domain, conditions, target, term):
    if not isinstance(target.values, range) or term.kind is not int:
        return False
    form = normalize(term, domain.parameters)
    if form is None:
        return False
    lo, step, _ = grid(target)
    if (form.base - lo) % step or any(c % step for c in form.terms.values()):
        return False
    lower = -form.scale(-1).upper(domain.parameters, conditions)
    upper = form.upper(domain.parameters, conditions)
    return lo <= lower and upper <= target.values[-1]


def same(domain, x, y):
    a, b = normalize(x, domain.parameters), normalize(y, domain.parameters)
    return a is not None and a == b


def solve(term, value, params, point):
    form = normalize(term, params, point)
    if form is None or len(form.terms) != 1:
        return None
    key, coeff = next(iter(form.terms.items()))
    step, remainder = divmod(value - form.base, coeff)
    if remainder:
        return False
    first, stride, _ = grid(params[key])
    return key, first + stride * step
