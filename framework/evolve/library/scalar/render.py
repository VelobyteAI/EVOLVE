from ..data import require
from .parser import OPS


def render(definition, arguments, helpers):
    require(len(arguments) == definition.arity, "Scalar signature mismatch")

    def variable(index):
        if index < definition.arity:
            return arguments[index]
        return f"local{index - definition.arity}"

    def visit(term):
        op = term[0]
        if op == "value":
            return str(term[1]).lower()
        if op == "var":
            return variable(term[1])
        if op == "let":
            lines = [f"let {variable(i)} = {visit(value)};" for i, value in term[1]]
            return " ".join([*lines, visit(term[2])])
        if op == "call":
            args = ", ".join(visit(arg) for arg in term[2])
            return f"{helpers[term[1]]}({args})"
        if op == "if":
            return f"if {visit(term[1])} {{ {visit(term[2])} }} else {{ {visit(term[3])} }}"
        if op == "!":
            return f"!({visit(term[1])})"
        require(op in OPS, "Unsupported scalar operator")
        return f"(({visit(term[1])}) {op} ({visit(term[2])}))"

    return visit(definition.body)
