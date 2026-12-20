from typing import ClassVar

from ..data import require
from .limits import check_cost
from .parser import Parser

RELATIONS = {"<": "<", ">": ">", "<=": "≤", ">=": "≥", "==": "≡", "!=": "≢"}
CONNECTIVES = {"->": "→", "&&": "×"}
ARITHMETIC = {"+", "-", "*"}


class Assertion(Parser):
    operators: ClassVar = {
        "->": (1,),
        "&&": (2,),
        **{op: (3,) for op in RELATIONS},
        "+": (4,),
        "-": (4,),
        "*": (5,),
    }


def _render(term, names, proposition):
    op = term[0]
    if op in CONNECTIVES or op in RELATIONS:
        require(proposition, "A comparison cannot be used as a number")
        logical = op in CONNECTIVES
        symbol = (CONNECTIVES if logical else RELATIONS)[op]
        left = _render(term[1], names, logical)
        right = _render(term[2], names, logical)
        return f"({left} {symbol} {right})"
    require(not proposition, "Expected a comparison in the helper guarantee")
    if op == "var":
        return names[term[1]]
    if op == "value":
        require(type(term[1]) is int, "Expected an unsigned number")
        return str(term[1])
    require(op in ARITHMETIC, "Expected arithmetic over arguments and result")
    left = _render(term[1], names, False)
    right = _render(term[2], names, False)
    return f"({left} {op} {right})"


def predicate(source, args):
    parser = Assertion(source, (*args, "result"), {})
    term = parser.expr(1)
    require(not parser.peek(), "Unexpected trailing assertion tokens")
    check_cost(term, {})
    names = [f"arg{i}" for i in range(len(args))] + ["result"]
    return _render(term, names, True)
