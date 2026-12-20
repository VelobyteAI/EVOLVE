from ..library.checks import distinct_witness


def _id(symbol):
    return str(int.from_bytes(symbol.encode("ascii"), "big"))


def _names(values):
    return "[" + ", ".join(map(_id, values)) + "]"


def _facts(values):
    return _names(sorted(values))


def path(family, basis):
    def operation(call):
        law = basis.primitive(call.op)
        return f"⟨{_id(law.transition)}, {_facts(law.needs)}, {_facts(law.emits)}⟩"

    steps = "[" + ", ".join(map(operation, family.calls)) + "]"
    local = _facts(family.needs - basis.environment(family.needs))
    ambient = _facts(basis.environment(family.needs))
    return (
        f"theorem path_{family.id[7:]} :\n"
        f"    Scope.valid {ambient} {local} {_names(family.pattern)} {steps} {_facts(family.emits)}"
        " = true := by decide\n"
    )


def guards(edge, catalog):
    a, b = catalog.family(edge.left), catalog.family(edge.right)
    premise = _facts(a.needs | edge.when)
    checks = [
        f"Scope.covers {premise} {_facts(b.needs)}",
        f"Scope.covers {_facts(b.emits)} {_facts(a.emits)}",
    ]
    if edge.kind == "equal":
        checks.extend(
            [
                f"Scope.covers {_facts(b.needs | edge.when)} {_facts(a.needs)}",
                f"Scope.covers {_facts(a.emits)} {_facts(b.emits)}",
            ]
        )
    statement = " && ".join(checks)
    return f"theorem guards_{edge.id[7:]} : ({statement}) = true := by decide\n"


def witnesses(catalog, family, render, conditions, number):
    terms = [arg for call in family.calls for arg in call.args.values()]
    pairs = distinct_witness(family.domain, terms, catalog.get(family.id).get("witnesses", {}))
    for index, (key, (x, y)) in enumerate(pairs.items()):
        term = next(t for t in terms if t.value(x) != t.value(y))
        a, b = [{k: f"({number(v)} : Int)" for k, v in point.items()} for point in (x, y)]
        propositions = [*conditions(family.domain, a), *conditions(family.domain, b)]
        propositions += [f"{a[k]} = {b[k]}" for k in a if k != key]
        propositions.extend([f"{a[key]} ≠ {b[key]}", f"{render(term, a)} ≠ {render(term, b)}"])
        yield (
            f"theorem witness_{family.id[7:]}_{index} :\n    "
            + " ∧ ".join(propositions)
            + " := by\n  exact ⟨"
            + ", ".join("by decide" for _ in propositions)
            + "⟩\n"
        )
