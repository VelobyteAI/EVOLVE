from ..data import integer, require
from .limits import MAX_WORK
from .parser import MAX, OPS


def evaluate(definition, helpers, inputs):
    work = MAX_WORK

    def compute(term, env):
        nonlocal work
        work -= 1
        require(work >= 0, "Witness work budget exceeded")
        op = term[0]
        if op == "value":
            return term[1]
        if op == "var":
            return env[term[1]]
        if op == "let":
            local = env.copy()
            for index, expr in term[1]:
                local[index] = compute(expr, local)
            return compute(term[2], local)
        if op == "call":
            args = {i: compute(x, env) for i, x in enumerate(term[2])}
            return compute(helpers[term[1]].body, args)
        x = compute(term[1], env)
        if op == "if":
            require(type(x) is bool, "Condition must be boolean")
            return compute(term[2 if x else 3], env)
        if op == "!":
            return not x if type(x) is bool else MAX ^ x
        if op == "&&" and x is False:
            return False
        if op == "||" and x is True:
            return True
        y = compute(term[2], env)
        if op in ("<<", ">>"):
            integer(y, minimum=0, maximum=63)
        if op in ("/", "%"):
            require(y != 0, "Zero divisor")
        require(type(x) is type(y), "Mismatched expression operands")
        result = OPS[op][1](x, y)
        return result if type(result) is bool else integer(result, minimum=0, maximum=MAX)

    return integer(compute(definition.body, dict(enumerate(inputs))), minimum=1, maximum=min(inputs[:2]))
