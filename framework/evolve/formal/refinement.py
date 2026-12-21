from ..library.data import integer, require
from ..library.expr import expression

OPS = {
    "add": "+",
    "sub": "-",
    "mul": "*",
    "le": "<=",
    "lt": "<",
    "eq": "==",
    "ne": "!=",
    "any": "||",
    "all": "&&",
}


class Formula:
    def __init__(self, atoms):
        self.atoms = atoms
        self.lines = []
        self.count = 0
        self.names = {}

    def number(self, value):
        if type(value) is bool:
            return str(value).lower()
        if type(value) is str:
            value = self.atoms.setdefault(value, len(self.atoms) + 1)
        return str(integer(value)) + "i64"

    def let(self, value):
        result = f"t{self.count}"
        self.count += 1
        self.lines.append(f"let {result} = {value};")
        return result

    def term(self, expr, env):
        if expr.op == "literal":
            return self.number(expr.args[0])
        if expr.op == "get":
            return env[expr.args[0]]
        args = tuple(self.term(child, env) for child in expr.args)
        op = expr.op
        tag = (op, args)
        if tag in self.names:
            return self.names[tag]
        if op == "if":
            value = f"if {args[0]} {{ {args[1]} }} else {{ {args[2]} }}"
        elif op in ("min", "max"):
            a, b = args
            order = "<" if op == "min" else ">"
            value = f"if {a} {order} {b} {{ {a} }} else {{ {b} }}"
        elif op in ("div", "mod"):
            a, b = args
            rem = self.let(f"{a} % {b}")
            if op == "div":
                q = self.let(f"{a} / {b}")
                value = f"if {rem} < 0 {{ {q} - 1 }} else {{ {q} }}"
            else:
                value = f"if {rem} < 0 {{ {rem} + {b} }} else {{ {rem} }}"
        else:
            value = (" " + OPS[op] + " ").join(args)
        result = self.let(value)
        self.names[tag] = result
        return result

    def check(self, condition, *, assume=False):
        verdict = "true" if assume else "false"
        self.lines.append(f"if !({condition}) {{ return {verdict}; }}")

    def domain(self, domain, bindings, *, assume=False):
        for name, control in domain.parameters.items():
            v, values = bindings[name], control.values
            if isinstance(values, range):
                lo, hi = self.number(values.start), self.number(values[-1])
                self.check(f"{lo} <= {v} && {v} <= {hi}", assume=assume)
                if values.step != 1:
                    self.check(f"({v} - ({lo})) % {self.number(values.step)} == 0", assume=assume)
            else:
                valid = " || ".join(f"{v} == {self.number(x)}" for x in values)
                self.check(valid, assume=assume)
        for term in domain.conditions:
            self.check(self.term(term, bindings), assume=assume)

    def mapping(self, spec, source, env):
        return {k: self.term(expression(value, source.parameters), env) for k, value in spec.items()}

    def literal_row(self, point):
        return {k: self.number(value) for k, value in point.items()}

    def cover(self, required, provided):
        for key in sorted(required):
            needle = self.number(key)
            available = " || ".join(f"{needle} == {self.number(value)}" for value in sorted(provided))
            self.check(available or "false")

    def body(self, name, params=None):
        args = ", ".join(f"{v}: {'bool' if kind is bool else 'i64'}" for v, kind in (params or []))
        requires = "\n    ".join([*self.lines, "true"])
        return f"#[total]\nfn {name}({args}) -> bool\n    ensures {{ result ≡ true }}\n{{\n    {requires}\n}}\n"


def path(catalog, family, f, env):
    facts = family.needs
    f.check(f"0 < {f.number(len(family.pattern))}")
    for transition, call in zip(family.pattern, family.calls, strict=True):
        primitive = call.contract(catalog.basis)
        f.check(f"{f.number(transition)} == {f.number(primitive.transition)}")
        f.cover(primitive.needs, facts)
        args = {k: f.term(term, env) for k, term in call.args.items()}
        f.domain(primitive.controls, args)
        for name, value in args.items():
            if name.startswith("@") and name != "@program":
                f.check(f"0 <= {value} && {value} <= 9007199254740991i64")
        facts = primitive.emits | catalog.contract(family).environment(family.needs)
    f.cover(family.emits, facts)
    for step in catalog.get(family.id)["plan"]:
        if "use" in step:
            child = catalog.family(step["use"])
            f.domain(child.domain, f.mapping(step["args"], family.domain, env))


def relationship(catalog, edge, f, env):
    left, right = catalog.family(edge.left), catalog.family(edge.right)
    f.cover(right.needs, left.needs | edge.when)
    f.cover(left.emits, right.emits)
    if edge.kind == "equal":
        f.cover(left.needs, right.needs | edge.when)
        f.cover(right.emits, left.emits)
        mapped = env
    else:
        mapped = {k: f.term(term, env) for k, term in edge.mapping.items()}
    f.domain(right.domain, mapped)
    require(left.pattern == right.pattern, "Different relationship boundaries")
    for before, after in zip(left.pattern, right.pattern, strict=True):
        f.check(f"{f.number(before)} == {f.number(after)}")
    for a, b in zip(left.calls, right.calls, strict=True):
        f.check(f"{f.number(a.op)} == {f.number(b.op)}")
        require(a.args.keys() == b.args.keys(), "Different relationship controls")
        private = a.contract(catalog.basis).internal if edge.kind == "equal" else ()
        for key, term in a.args.items():
            if key not in private:
                f.check(f"{f.term(term, env)} == {f.term(b.args[key], mapped)}")


def witness(catalog, family, f):
    from ..library.checks import distinct_witness

    raw = catalog.get(family.id)
    terms = list(family.coordinates().values())
    evidence = distinct_witness(family.domain, terms, raw.get("witnesses", {}))
    for key, (a, b) in evidence.items():
        first, second = f.literal_row(a), f.literal_row(b)
        f.domain(family.domain, first)
        f.domain(family.domain, second)
        for k in first:
            op = "!=" if k == key else "=="
            f.check(f"{first[k]} {op} {second[k]}")
        term = next(t for t in terms if t.value(a) != t.value(b))
        f.check(f"{f.term(term, first)} != {f.term(term, second)}")
    trial = raw.get("trial")
    if not trial:
        return
    before = catalog.family(trial["baseline"])
    old = f.literal_row(before.domain.bind(trial["baseline_parameters"]))
    new = f.literal_row(family.domain.bind(trial["parameters"]))
    f.domain(before.domain, old)
    f.domain(family.domain, new)
    if trial["objective"] == "prompt_steps":
        x = f.term(before.calls[0].args["tokens"], old)
        y = f.term(family.calls[0].args["tokens"], new)
        q = f.number(trial["workload"]["prompt"])
        f.check(f"({q}+{y}-1)/{y} < ({q}+{x}-1)/{x}")
    if trial["objective"] == "adaptive":
        from .program import demonstrations

        call = family.calls[0]
        for example, point in demonstrations(family, trial):
            bound = f.literal_row(point)
            f.domain(family.domain, bound)
            for k, t in before.calls[0].args.items():
                f.check(f"{f.term(t, old)} == {f.term(call.args[k], bound)}")
            remaining, budget, pressure, position, *controls = example.inputs
            for name, value in zip(call.algorithm.inputs, controls, strict=True):
                f.check(f"{f.term(call.args['@' + name], bound)} == {f.number(value)}")
            decision = call.decision
            if decision.rank_limit:
                f.check(f"{f.number(remaining)} <= {f.number(decision.rank_limit)}")
                f.check(f"{f.number(remaining)} == {f.number(budget)}")
            else:
                f.check(f"{f.term(call.args[decision.budget], bound)} == {f.number(budget)}")
                f.check(f"{f.number(position)} + {f.number(remaining)} <= 16777216i64")
                if decision.singleton in family.needs:
                    f.check(f"{f.number(pressure)} == 1i64")
                if decision.single:
                    key, test = decision.single
                    f.check(
                        f"{f.term(call.args[key], bound)} != {f.number(test)} || {f.number(pressure)} == 1i64"
                    )
            f.check(f"0 < {f.number(pressure)} && 0 < {f.number(position)}")
            f.check(
                f"0 < {f.number(example.result)} && {f.number(example.result)} <= {f.number(min(budget, remaining))}"
            )


def emit(catalog, selected, *, admission=None):
    atoms = {}
    code = ["#![never_panics]"]
    entry = []
    for i, key in enumerate(sorted(selected)):
        edge = catalog.relations.get(key)
        family = catalog.family(edge.left if edge else key)
        source = family.domain
        names = {k: f"v{j}" for j, k in enumerate(source.parameters)}
        params = [(v, source.parameters[k].kind) for k, v in names.items()]
        name = f"entry_{i}_{key[7:23]}"
        universal = Formula(atoms)
        universal.domain(source, names, assume=True)
        if edge:
            relationship(catalog, edge, universal, names)
        else:
            path(catalog, family, universal, names)
        extra = []
        concrete = Formula(atoms)
        if not edge and family.program:
            from .flow import certify

            extra = certify(family, catalog.get(key), universal, concrete, names, params, catalog=catalog)
        code.append(universal.body(name, params))
        if edge and edge.kind == "equal":
            from dataclasses import replace

            reverse = replace(edge, left=edge.right, right=edge.left)
            other = catalog.family(edge.right).domain
            require(source.parameters.keys() == other.parameters.keys(), "Mismatched equality parameters")
            backward = Formula(atoms)
            backward.domain(other, names, assume=True)
            relationship(catalog, reverse, backward, names)
            code.append(backward.body("reverse_" + name, params))
            back_values = other.bind()
            args = ", ".join(backward.number(back_values[k]) for k in names)
            entry.append(f"if !reverse_{name}({args}) {{ return 1; }}")
        default = concrete.literal_row(source.bind())
        concrete.domain(source, default)
        if not edge:
            witness(catalog, family, concrete)
        code.append(concrete.body(f"instance_{i}"))
        args = ", ".join([*default.values(), *extra])
        entry.append(f"if !{name}({args}) || !instance_{i}() {{ return 1; }}")
    if admission is not None:
        from . import novelty

        novelty.append(catalog, selected, admission, atoms, code, entry)
    from .composition import finish

    return finish(code, entry), atoms
