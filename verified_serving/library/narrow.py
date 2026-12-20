"""Conservative propagation for locked controls, shared by search and admission.

Infer a single value only for invertible equalities. All conditions remain
present and are evaluated at the final binding. Unsupported forms stay lazy.
"""

from .linear import solve


def _solve(term, value, point):
    while term.op in ("add", "sub", "mul"):
        parent = term.op
        left, right = term.args
        if right.variables <= point.keys():
            num = right.value(point)
            term, swapped = left, False
        elif left.variables <= point.keys():
            num = left.value(point)
            term, swapped = right, True
        else:
            return None
        if left.kind is not int or right.kind is not int:
            return None
        if parent == "add":
            value -= num
        elif parent == "sub":
            value = num - value if swapped else value + num
        elif num:
            if value % num:
                return False
            value //= num
        else:
            return None if value == 0 else False
    if term.op == "get":
        return term.args[0], value
    return None


def propagate(parameters, conditions, point):
    equalities = [test.args for test in conditions if test.op == "eq"]
    while equalities:
        changed = False
        for a, b in equalities:
            if b.variables <= point.keys():
                expr, known = a, b
            elif a.variables <= point.keys():
                expr, known = b, a
            else:
                continue
            if expr.variables <= point.keys():
                if expr.value(point) != known.value(point):
                    return False
                continue
            solved = _solve(expr, known.value(point), point)
            if solved is None:
                solved = solve(expr, known.value(point), parameters, point)
            if solved is False:
                return False
            if solved is not None:
                key, value = solved
                if not parameters[key].allows(value):
                    return False
                point[key] = value
                changed = True
        if not changed:
            break
    return True
