import re
from dataclasses import dataclass

from .data import fields, frozen, identity, require
from .expr import expression, literal
from .scalar import analyze, parse_law, render_function

NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
TOKEN = re.compile(r"[a-z][a-z_0-9]*|[0-9]+(?:u64)?|[(){};,+*/%=!&|<>^-]")
PAIR = {")": "(", "]": "[", "}": "{"}
BOUND = ("remaining", "budget", "pressure", "position")
LIMIT = 2**53 - 1


def name(s):
    require(
        type(s) is str and NAME.fullmatch(s) and s not in (*BOUND, "main", "choose", "evaluate", "result"),
        "Reserved identifier",
    )
    return s


def content(parts):
    require(type(parts) is list and 1 <= len(parts) <= 96, "Supply lines of a pure function")
    for line in parts:
        require(
            type(line) is str and line and line.isprintable() and line.isascii() and line.strip() == line,
            "Expected printable, nonempty ASCII lines without outer spaces. Use evolve package",
        )
    text = " ".join(parts)
    require(
        not any(t in text for t in ("/*", "*/", "//", "::", "--", "{-", "-}", "/-", "-/")),
        "Only comment-free function terms are admitted",
    )
    tokens = TOKEN.findall(text)
    require(
        "".join(tokens) == text.replace(" ", "") and len(tokens) <= 512,
        "Unsupported token or program too large",
    )
    stack = []
    for token in tokens:
        if token in PAIR.values():
            stack.append(token)
            require(len(stack) <= 24, "Excessive source nesting")
        elif token in PAIR:
            require(stack and stack.pop() == PAIR[token], "Invalid function term")
    require(not stack, "Unbalanced function term")
    return text


def function(item):
    fields(item, ("name", "arguments", "body", "ensures"))
    label = name(item["name"])
    args = item["arguments"]
    require(
        type(args) is list and len(args) <= 16 and len(set(map(name, args))) == len(args),
        "Invalid helper arguments",
    )
    law = parse_law(content(item["ensures"]), args)
    body = content(item["body"])
    return label, tuple(args), law, body


@dataclass(frozen=True, slots=True)
class Algorithm:
    inputs: tuple
    helpers: tuple
    body: str

    @property
    def id(self):
        return identity([self.inputs, self.helpers, self.body])

    @property
    def marker(self):
        return "p" + self.id[7:]

    @property
    def normalized(self):
        return analyze(self, BOUND)[0].id

    def lower(self):
        root, helpers = analyze(self, BOUND)
        labels = {key: f"helper{i}" for i, key in enumerate(helpers)}
        functions = []
        for (_, args, law, _), (key, definition) in zip(self.helpers, helpers.items(), strict=True):
            names = tuple(f"arg{i}" for i in range(len(args)))
            functions.append((labels[key], names, render_function(definition, names, labels), [law]))
        names = (*BOUND, *(f"control{i}" for i in range(len(self.inputs))))
        return functions, names, render_function(root, names, labels)

    def values(self, point):
        return tuple(point["@" + k] for k in self.inputs)

    def describe(self):
        return dict(source=self.id, inputs=list(self.inputs), helpers=[x[0] for x in self.helpers])


def read(step, source, args, decision):
    if "rattle" not in step:
        return None, args
    require(
        decision is not None,
        "This operation has no selection to make",
    )
    spec = fields(step["rattle"], ("inputs", "body"), ("functions",))
    extra = spec.get("functions", [])
    require(type(extra) is list and len(extra) <= 12, "Too many helper definitions")
    helpers = tuple(function(f) for f in extra)
    definitions = {row[0] for row in helpers}
    require(len(definitions) == len(helpers), "Duplicate helper")
    bindings = spec["inputs"]
    require(type(bindings) is dict and len(bindings) <= 24, "Invalid function controls")
    inputs = tuple(sorted(map(name, bindings)))
    program = Algorithm(inputs, helpers, content(spec["body"]))
    require(
        len(program.body) + sum(len(r[2]) + len(r[3]) for r in helpers) <= 8192, "Oversized implementation"
    )
    analyze(program, BOUND)
    values = dict(args)
    values["@program"] = literal(program.marker)
    for key in inputs:
        term = expression(bindings[key], source.parameters)
        require(term.kind is int, "Map controls to unsigned integers")
        low, high = term.bounds(source.parameters)
        require(0 <= low <= high <= LIMIT, "Out of range program input")
        values["@" + key] = term
    return program, frozen(values)
