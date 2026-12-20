import operator
import re
from dataclasses import dataclass

from .data import identity, integer, require

LEX = re.compile(r"[a-z][a-z0-9_]*|[0-9]+(?:u64)?|&&|\|\||[=!<>]=|<<|>>|[(){},;+*/%&|<>=!^-]")
OPS = {
    "||": (1, operator.or_),
    "&&": (2, operator.and_),
    "==": (3, operator.eq),
    "!=": (3, operator.ne),
    "<=": (3, operator.le),
    ">=": (3, operator.ge),
    "<": (3, operator.lt),
    ">": (3, operator.gt),
    "|": (4, operator.or_),
    "^": (5, operator.xor),
    "&": (6, operator.and_),
    "<<": (7, operator.lshift),
    ">>": (7, operator.rshift),
    "+": (8, operator.add),
    "-": (8, operator.sub),
    "*": (9, operator.mul),
    "/": (9, operator.floordiv),
    "%": (9, operator.mod),
}
RESERVED = {"if", "else", "let", "true", "false", "return", "mut", "as", "u64", "self"}
MAX = 2**64 - 1


@dataclass(frozen=True, slots=True)
class Definition:
    body: tuple
    arity: int
    dependencies: frozenset

    @property
    def id(self):
        return identity([self.arity, self.body])


class Parser:
    def __init__(self, source, arguments, definitions):
        self.tokens = LEX.findall(source)
        require("".join(self.tokens) == source.replace(" ", ""), "Expected a pure scalar program")
        require(not set(arguments) & (RESERVED | definitions.keys()), "Ambiguous program argument")
        self.refs = {arg: i for i, arg in enumerate(arguments)}
        self.count = len(arguments)
        self.start = self.count
        self.calls = set()
        self.used = set()
        self.definitions = definitions
        self.at = 0

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def consume(self, want=None):
        token = self.peek()
        require(token and (want is None or token == want), "Malformed Rattle term")
        self.at += 1
        return token

    def block(self, depth=0):
        require(depth <= 32, "Function too deep")
        saved = self.refs.copy()
        bindings = []
        while self.peek() == "let":
            self.consume("let")
            variable = self.consume()
            require(
                re.fullmatch("[a-z][a-z0-9_]{0,31}", variable)
                and variable not in RESERVED
                and variable not in self.refs
                and variable not in self.definitions,
                "Invalid local",
            )
            self.consume("=")
            value = self.expr(depth + 1)
            self.consume(";")
            self.refs[variable] = self.count
            self.count += 1
            bindings.append((self.refs[variable], value))
        returning = self.peek() == "return"
        if returning:
            self.consume()
        expression = self.expr(depth + 1)
        if returning:
            self.consume(";")
        self.refs = saved
        require(all(index in self.used for index, _ in bindings), "Unreferenced local")
        return ("let", tuple(bindings), expression) if bindings else expression

    def expr(self, depth, precedence=1):
        require(depth <= 42, "Term too deep")
        first = self.consume()
        if first == "if":
            test = self.expr(depth + 1)
            yes = self.brace(depth)
            self.consume("else")
            no = self.expr(depth + 1, 10) if self.peek() == "if" else self.brace(depth)
            left = ("if", test, yes, no)
        elif first == "(":
            left = self.expr(depth + 1)
            self.consume(")")
        elif first == "!":
            left = ("!", self.expr(depth + 1, 10))
        elif first[0].isdigit():
            left = ("value", integer(int(first.removesuffix("u64")), minimum=0, maximum=MAX))
        elif first in ("true", "false"):
            left = ("value", first == "true")
        elif first in self.refs:
            index = self.refs[first]
            self.used.add(index)
            left = ("var", index)
        else:
            require(first in self.definitions, "Only earlier pure definitions can be called")
            helper = self.definitions[first]
            self.consume("(")
            values = []
            if self.peek() != ")":
                while True:
                    values.append(self.expr(depth + 1))
                    if self.peek() != ",":
                        break
                    self.consume()
            self.consume(")")
            require(len(values) == helper.arity, "Wrong helper arity")
            self.calls.add(helper.id)
            self.calls.update(helper.dependencies)
            left = ("call", helper.id, tuple(values))
        while self.peek() in OPS and OPS[self.peek()][0] >= precedence:
            op = self.consume()
            left = (op, left, self.expr(depth + 1, OPS[op][0] + 1))
        return left

    def brace(self, depth):
        self.consume("{")
        result = self.block(depth + 1)
        self.consume("}")
        return result

    def parse(self):
        body = self.block()
        require(not self.peek(), "Unexpected trailing Rattle tokens")
        return Definition(body, self.start, frozenset(self.calls))


def analyze(program, bound):
    definitions = {}
    for name, args, _, body, _ in program.helpers:
        require(name not in RESERVED, "Reserved helper name")
        term = Parser(body, args, definitions).parse()
        require(term.id not in {f.id for f in definitions.values()}, "Repeated helper")
        definitions[name] = term
    parser = Parser(program.body, (*bound, *program.inputs), definitions)
    root = parser.parse()
    require(root.dependencies == {f.id for f in definitions.values()}, "Unused helper")
    require(set(range(len(bound), root.arity)) <= parser.used, "Unused program argument")
    return root, {f.id: f for f in definitions.values()}


def evaluate(definition, helpers, inputs):
    work = 8192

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
