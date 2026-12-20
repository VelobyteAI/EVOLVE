"""Translate checked, bounded binding expressions into closed Lean obligations.

Only generated identifiers and integers enter Lean. Symbols use a one-to-one
encoding within their declared type. No package can supply tactics or imports.
"""

from pathlib import Path

from ..library import resource
from ..library.data import BudgetExceeded
from ..library.expr import expression
from . import presets, structure


def number(value):
    if type(value) is str:
        return str(int.from_bytes(b"\x01" + value.encode("ascii"), "big"))
    return str(int(value))


def render(term, env):
    op = term.op
    if op == "get":
        return env[term.args[0]]
    if op == "literal":
        return f"({number(term.args[0])} : Int)"
    args = [render(arg, env) for arg in term.args]
    if op == "if":
        return f"(if {args[0]} = 1 then {args[1]} else {args[2]})"
    if op in ("min", "max"):
        return f"({op} {args[0]} {args[1]})"
    if op in ("all", "any"):
        join = " ∧ " if op == "all" else " ∨ "
        test = join.join(f"{arg} = 1" for arg in args)
        return f"(if {test} then 1 else 0 : Int)"
    symbol = dict(add="+", sub="-", mul="*", div="/", mod="%", eq="=", ne="≠", le="≤", lt="<")[op]
    body = f"({args[0]} {symbol} {args[1]})"
    return f"(if {body} then 1 else 0 : Int)" if term.kind is bool else body


def conditions(domain, env):
    for name, param in domain.parameters.items():
        v, choices = env[name], param.values
        if isinstance(choices, range):
            yield f"({choices.start} ≤ {v} ∧ {v} ≤ {choices[-1]})"
            if choices.step != 1:
                yield f"(({v} - ({choices.start})) % {choices.step} = 0)"
        else:
            yield "(" + " ∨ ".join(f"{v} = {number(x)}" for x in choices) + ")"
    for expr in domain.conditions:
        yield f"({render(expr, env)} = 1)"


def _env(domain):
    return {name: f"p{i}" for i, name in enumerate(domain.parameters)}


def _goal(label, env, assumes, conclusion):
    binders = " ".join(f"({p} : Int)" for p in env.values())
    premise = " →\n    ".join([*assumes, conclusion])
    return f"theorem {label} {binders} :\n    {premise} := by\n  intros\n  omega\n"


def _family(family, basis):
    env = _env(family.domain)
    assumes = list(conditions(family.domain, env))
    for i, call in enumerate(family.calls):
        target = basis.primitive(call.op).controls
        args = {k: render(v, env) for k, v in call.args.items()}
        for j, check in enumerate(conditions(target, args)):
            yield _goal(f"valid_{family.id[7:]}_{i}_{j}", env, assumes, check)
    # Recheck parameter validity at composition boundaries, even if the
    # flattened primitive signature is less restrictive than its component.


def _components(catalog, family):
    env = _env(family.domain)
    assumes = list(conditions(family.domain, env))
    for i, step in enumerate(catalog.get(family.id)["plan"]):
        if "use" in step:
            component = catalog.family(step["use"])
            args = {
                k: render(expression(raw, family.domain.parameters), env) for k, raw in step["args"].items()
            }
            for j, check in enumerate(conditions(component.domain, args)):
                yield _goal(f"applies_{family.id[7:]}_{i}_{j}", env, assumes, check)


def _relation(edge, catalog):
    a, b = catalog.family(edge.left), catalog.family(edge.right)
    env = _env(a.domain)
    assumes = list(conditions(a.domain, env))
    mapped = env
    if edge.kind == "specialize":
        mapped = {k: render(v, env) for k, v in edge.mapping.items()}
        for j, check in enumerate(conditions(b.domain, mapped)):
            yield _goal(f"total_{edge.id[7:]}_{j}", env, assumes, check)
    for idx, (left, right) in enumerate(zip(a.calls, b.calls, strict=True)):
        # Distinct protected operations are distinct symbols. Equality may
        # erase only arguments declared internal by the provider's contract.
        yield _goal(
            f"op_{edge.id[7:]}_{idx}", env, assumes, f"({number(left.op)} : Int) = {number(right.op)}"
        )
        hidden = catalog.basis.primitive(left.op).internal if edge.kind == "equal" else ()
        for j, name in enumerate(sorted(left.args)):
            if name in hidden:
                continue
            x, y = render(left.args[name], env), render(right.args[name], mapped)
            yield _goal(f"same_{edge.id[7:]}_{idx}_{j}", env, assumes, f"{x} = {y}")


def obligations(catalog, keys=None):
    for key in sorted(catalog.objects if keys is None else keys):
        if key in catalog.families:
            family = catalog.family(key)
            yield structure.path(family, catalog.basis)
            yield from structure.witnesses(catalog, family, render, conditions, number)
            yield from _family(family, catalog.basis)
            yield from _components(catalog, family)
            trial = catalog.get(key).get("trial")
            if trial and trial["objective"] == "prompt_steps":
                yield resource.proof(family, trial, catalog.family(trial["baseline"]), render, number)
        else:
            yield structure.guards(catalog.relations[key], catalog)
            yield from _relation(catalog.relations[key], catalog)


def script(catalog, keys=None, max_bytes=2_000_000):
    from . import emit

    selected = sorted(catalog.objects if keys is None else keys)
    scope = Path(__file__).with_name("Scope.lean").read_text()
    library = Path(__file__).with_name("Library.lean").read_text()
    parts = [library, scope.removeprefix("import Std"), f"namespace Receipt_{catalog.id[7:]}\n"]
    count = 0
    from itertools import chain

    generated = chain(obligations(catalog, selected), presets.bridges(catalog, selected, emit))
    for goal in generated:
        if goal.startswith("theorem ") or " : Verified.Preset " in goal:
            count += 1
        max_bytes -= len(goal.encode())
        if max_bytes < 0:
            raise BudgetExceeded("Proof input exceeded budget")
        parts.append(goal)
    parts.append(f"end Receipt_{catalog.id[7:]}\n")
    return "\n".join(parts), count
