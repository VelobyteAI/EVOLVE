"""Decidable certificates for typed plan expressions and total parameter maps."""

from . import linear
from .data import BudgetExceeded, Invalid, require
from .domain import translate

MAX_CASES = 16384
MAX_WORK = 1_000_000


def cases(domain, cost=1):
    bound = domain.size_bound
    if bound > MAX_CASES or bound * cost > MAX_WORK:
        raise BudgetExceeded("Cannot certify this domain symbolically within the admission budget")
    yield from domain.points(budget=bound * (len(domain.parameters) + 1))


def inclusion(source, target, mapping):
    """Prove all values translate. Fall back to exhaustive finite checks only."""
    require(mapping.keys() == target.parameters.keys(), "Incomplete parameter mapping")
    facts = linear.guards(source)
    fits = all(
        p.covers(mapping[k], source.parameters) or linear.covers(source, facts, p, mapping[k])
        for k, p in target.parameters.items()
    )
    inherited = all(linear.entails(source, facts, c.substitute(mapping)) for c in target.conditions)
    if not (fits and inherited):
        for point in cases(source, len(mapping) + len(target.conditions)):
            target.bind(translate(mapping, point))


def distinct_witness(domain, terms, witnesses):
    """Every free variable needs two legal points differing in that variable alone.

    The difference must reach a concrete primitive argument. The default is
    tried first. Custom witness points can be supplied for correlated guards.
    """
    parameters = domain.parameters
    require(type(witnesses) is dict and witnesses.keys() <= parameters.keys(), "Unexpected witness")
    default = domain.bind()
    evidence = {}
    for key, param in parameters.items():
        active = [t for t in terms if key in t.variables]
        require(active, f"Unused parameter {key}")
        if key in witnesses:
            pair = witnesses[key]
            require(type(pair) is list and len(pair) == 2, "Supply two witness points")
            a, b = [domain.bind(x) for x in pair]
            require(all(a[k] == b[k] for k in parameters if k != key), "Witness changes another parameter")
            require(any(t.value(a) != t.value(b) for t in active), f"Constant parameter {key}")
            evidence[key] = (a, b)
        else:
            options = param.values
            probes = [*options[:16], options[-1]]
            for value in probes:
                p = dict(default, **{key: value})
                if all(c.value(p) for c in domain.conditions) and any(
                    t.value(p) != t.value(default) for t in active
                ):
                    evidence[key] = (default, p)
                    break
            else:
                raise Invalid(f"Supply a nonconstant witness for {key}")
    return evidence


def agree(domain, pairs):
    remaining = [(x, y) for x, y in pairs if x != y and not linear.same(domain, x, y)]
    if not remaining:
        return
    for point in cases(domain, len(remaining)):
        for left, right in remaining:
            require(
                left.kind is right.kind and left.value(point) == right.value(point),
                f"Specialization changes a concrete argument at {point}",
            )
