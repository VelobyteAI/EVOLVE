from dataclasses import dataclass

from ..data import MAX_NUMBER, Invalid, fields, frozen, integer, require, symbol
from .types import parse_type

MAX_EXPRS = 2048
MAX_STMTS = 512
MAX_FUNCS = 24
MAX_REGS = 32
MAX_DEPTH = 16

ARITH_OPS = frozenset({"add", "sub", "mul", "div", "mod", "min", "max"})
CMP_OPS = frozenset({"eq", "ne", "lt", "le"})
LOGIC_OPS = frozenset({"and", "or"})


@dataclass(frozen=True, slots=True)
class ExprNode:
    op: str
    args: tuple
    extra: object = None


@dataclass(frozen=True, slots=True)
class FnDef:
    name: str
    inputs: object
    output: object
    body: tuple


@dataclass(frozen=True, slots=True)
class ProgramSpec:
    mode: str
    inputs: object
    output: object
    state: object
    functions: object
    body: tuple


class Budget:
    def __init__(self):
        self.exprs = MAX_EXPRS
        self.stmts = MAX_STMTS

    def take_expr(self):
        self.exprs -= 1
        require(self.exprs >= 0, "Program exceeds expression budget")

    def take_stmt(self):
        self.stmts -= 1
        require(self.stmts >= 0, "Program exceeds statement budget")


def parse_expr(raw, budget, depth=0):
    require(depth <= MAX_DEPTH, "Expression exceeds depth bound")
    budget.take_expr()
    if raw is None or type(raw) is bool:
        return ExprNode("lit", (raw,))
    if type(raw) is int:
        integer(raw, minimum=-MAX_NUMBER, maximum=MAX_NUMBER)
        return ExprNode("lit", (raw,))
    if type(raw) is str:
        if raw.startswith("$"):
            return ExprNode("var", (symbol(raw[1:]),))
        return ExprNode("lit", (symbol(raw),))
    if raw == ["unit"]:
        return ExprNode("lit", (None,))
    require(type(raw) is list and 2 <= len(raw) <= 10, "Invalid expression form")
    op = raw[0]
    require(type(op) is str, "Expected expression operator")
    if op in ARITH_OPS or op in CMP_OPS:
        require(len(raw) == 3, f"Operator {op} requires two operands")
        return ExprNode(op, (parse_expr(raw[1], budget, depth + 1), parse_expr(raw[2], budget, depth + 1)))
    if op in LOGIC_OPS:
        require(2 <= len(raw) <= 9, f"Operator {op} requires 1 to 8 operands")
        return ExprNode(op, tuple(parse_expr(x, budget, depth + 1) for x in raw[1:]))
    if op == "not":
        require(len(raw) == 2, "Operator not requires one operand")
        return ExprNode(op, (parse_expr(raw[1], budget, depth + 1),))
    if op == "if":
        require(len(raw) == 4, "Operator if requires three operands")
        return ExprNode(op, tuple(parse_expr(x, budget, depth + 1) for x in raw[1:]))
    if op == "none":
        require(len(raw) == 2, "Operator none requires element type")
        return ExprNode("none", (), parse_type(raw[1]))
    if op in ("some", "is_some", "len", "map_keys", "bytes_len"):
        require(len(raw) == 2, f"Operator {op} requires one operand")
        return ExprNode(op, (parse_expr(raw[1], budget, depth + 1),))
    if op == "empty_list":
        require(len(raw) == 2, "Operator empty_list requires element type")
        return ExprNode("empty_list", (), parse_type(raw[1]))
    if op == "list":
        require(len(raw) == 3 and type(raw[2]) is list and len(raw[2]) <= 16, "Invalid list constructor")
        return ExprNode(
            "list", tuple(parse_expr(x, budget, depth + 1) for x in raw[2]), parse_type(raw[1])
        )
    if op in ("at", "map_has", "map_get"):
        require(len(raw) == 3, f"Operator {op} requires two operands")
        return ExprNode(op, (parse_expr(raw[1], budget, depth + 1), parse_expr(raw[2], budget, depth + 1)))
    if op == "slice":
        require(len(raw) == 4, "Operator slice requires three operands")
        return ExprNode(op, tuple(parse_expr(x, budget, depth + 1) for x in raw[1:]))
    if op == "record":
        require(len(raw) == 2 and type(raw[1]) is dict and len(raw[1]) <= 32, "Invalid record constructor")
        items = tuple((symbol(k), parse_expr(v, budget, depth + 1)) for k, v in sorted(raw[1].items()))
        return ExprNode("record", tuple(v for _, v in items), tuple(k for k, _ in items))
    if op == "field":
        require(len(raw) == 3 and type(raw[2]) is str, "Invalid field access")
        return ExprNode("field", (parse_expr(raw[1], budget, depth + 1),), symbol(raw[2]))
    if op == "with":
        require(
            len(raw) == 3 and type(raw[2]) is dict and 1 <= len(raw[2]) <= 32, "Invalid record update"
        )
        base = parse_expr(raw[1], budget, depth + 1)
        items = tuple((symbol(k), parse_expr(v, budget, depth + 1)) for k, v in sorted(raw[2].items()))
        return ExprNode("with", (base, *(v for _, v in items)), tuple(k for k, _ in items))
    if op == "empty_map":
        require(len(raw) == 3 and raw[1] in ("int", "symbol"), "Invalid empty_map types")
        return ExprNode("empty_map", (), (raw[1], parse_type(raw[2])))
    raise Invalid(f"Unknown expression operator {op!r}")


def _parse_block(raw, budget, depth=0):
    require(depth <= MAX_DEPTH, "Control nesting exceeds depth bound")
    require(type(raw) is list and len(raw) <= MAX_STMTS, "Expected statement list")
    return tuple(_parse_stmt(item, budget, depth) for item in raw)


def _parse_args(raw, budget, depth):
    require(type(raw) is dict and len(raw) <= 16, "Invalid argument mapping")
    return frozen({symbol(k): parse_expr(v, budget, depth + 1) for k, v in sorted(raw.items())})


def _parse_stmt(raw, budget, depth):
    require(type(raw) is dict, "Expected statement object")
    budget.take_stmt()
    if "let" in raw:
        fields(raw, ("let", "expr"))
        return ("let", symbol(raw["let"]), parse_expr(raw["expr"], budget, depth + 1))
    if "set" in raw:
        fields(raw, ("set", "expr"))
        return ("set", symbol(raw["set"]), parse_expr(raw["expr"], budget, depth + 1))
    if "push_back" in raw:
        fields(raw, ("push_back", "expr"))
        return ("push_back", symbol(raw["push_back"]), parse_expr(raw["expr"], budget, depth + 1))
    if "push_front" in raw:
        fields(raw, ("push_front", "expr"))
        return ("push_front", symbol(raw["push_front"]), parse_expr(raw["expr"], budget, depth + 1))
    if "pop_front" in raw:
        fields(raw, ("pop_front", "out"))
        return ("pop_front", symbol(raw["pop_front"]), symbol(raw["out"]))
    if "pop_at" in raw:
        fields(raw, ("pop_at", "index", "out"))
        return (
            "pop_at",
            symbol(raw["pop_at"]),
            parse_expr(raw["index"], budget, depth + 1),
            symbol(raw["out"]),
        )
    if "map_put" in raw:
        fields(raw, ("map_put", "key", "value"))
        return (
            "map_put",
            symbol(raw["map_put"]),
            parse_expr(raw["key"], budget, depth + 1),
            parse_expr(raw["value"], budget, depth + 1),
        )
    if "map_take" in raw:
        fields(raw, ("map_take", "key", "out"))
        return (
            "map_take",
            symbol(raw["map_take"]),
            parse_expr(raw["key"], budget, depth + 1),
            symbol(raw["out"]),
        )
    if "unpack" in raw:
        fields(raw, ("unpack", "fields"))
        mapping = raw["fields"]
        require(type(mapping) is dict and 1 <= len(mapping) <= 32, "Invalid unpack mapping")
        pairs = tuple((symbol(k), symbol(v)) for k, v in sorted(mapping.items()))
        return ("unpack", parse_expr(raw["unpack"], budget, depth + 1), pairs)
    if "if" in raw:
        fields(raw, ("if", "then"), ("else",))
        return (
            "if",
            parse_expr(raw["if"], budget, depth + 1),
            _parse_block(raw["then"], budget, depth + 1),
            _parse_block(raw.get("else", []), budget, depth + 1),
        )
    if "match_option" in raw:
        fields(raw, ("match_option", "var", "some", "none"))
        return (
            "match_option",
            parse_expr(raw["match_option"], budget, depth + 1),
            symbol(raw["var"]),
            _parse_block(raw["some"], budget, depth + 1),
            _parse_block(raw["none"], budget, depth + 1),
        )
    if "loop" in raw:
        fields(raw, ("loop",))
        spec = fields(raw["loop"], ("limit", "measure", "body"))
        return (
            "loop",
            parse_expr(spec["limit"], budget, depth + 1),
            parse_expr(spec["measure"], budget, depth + 1),
            _parse_block(spec["body"], budget, depth + 1),
        )
    if "service_loop" in raw:
        fields(raw, ("service_loop",))
        spec = fields(raw["service_loop"], ("max_idle", "body"))
        return (
            "service_loop",
            parse_expr(spec["max_idle"], budget, depth + 1),
            _parse_block(spec["body"], budget, depth + 1),
        )
    if "break" in raw:
        fields(raw, ("break",))
        require(raw["break"] is True, "Invalid break statement")
        return ("break",)
    if "drain" in raw:
        fields(raw, ("drain", "var", "body"))
        return (
            "drain",
            parse_expr(raw["drain"], budget, depth + 1),
            symbol(raw["var"]),
            _parse_block(raw["body"], budget, depth + 1),
        )
    if "drop_empty" in raw:
        fields(raw, ("drop_empty",))
        return ("drop_empty", symbol(raw["drop_empty"]))
    if "cap" in raw:
        fields(raw, ("cap", "args"), ("out",))
        out = symbol(raw["out"]) if "out" in raw else None
        return ("cap", symbol(raw["cap"]), _parse_args(raw["args"], budget, depth), out)
    if "call" in raw:
        fields(raw, ("call", "args"), ("out",))
        out = symbol(raw["out"]) if "out" in raw else None
        return ("call", symbol(raw["call"]), _parse_args(raw["args"], budget, depth), out)
    if "return" in raw:
        fields(raw, ("return",))
        return ("return", parse_expr(raw["return"], budget, depth + 1))
    raise Invalid("Unknown statement form")


def _parse_sig(raw):
    require(type(raw) is dict and len(raw) <= 16, "Invalid input signature")
    return frozen({symbol(k): parse_type(v) for k, v in sorted(raw.items())})


def parse_program(raw):
    fields(raw, ("mode", "inputs", "output", "body"), ("state", "functions"))
    mode = raw["mode"]
    require(mode in ("batch", "reactive"), "Unknown program mode")
    budget = Budget()
    inputs = _parse_sig(raw["inputs"])
    output = parse_type(raw["output"])
    raw_state = raw.get("state", {})
    require(type(raw_state) is dict and len(raw_state) <= MAX_REGS, "Invalid state table")
    state = {}
    for reg, item in sorted(raw_state.items()):
        symbol(reg)
        fields(item, ("type", "init"))
        state[reg] = (parse_type(item["type"]), parse_expr(item["init"], budget))
    raw_funcs = raw.get("functions", {})
    require(type(raw_funcs) is dict and len(raw_funcs) <= MAX_FUNCS, "Invalid function table")
    functions = {}
    for fname, item in sorted(raw_funcs.items()):
        symbol(fname)
        fields(item, ("inputs", "output", "body"))
        functions[fname] = FnDef(
            fname,
            _parse_sig(item["inputs"]),
            parse_type(item["output"]),
            _parse_block(item["body"], budget),
        )
    body = _parse_block(raw["body"], budget)
    return ProgramSpec(mode, inputs, output, frozen(state), frozen(functions), body)
