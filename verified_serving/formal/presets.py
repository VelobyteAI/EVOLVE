"""Produce a kernel-checked Preset for every edge using the actual argument map.

Points use fixed numbered slots in alphabetical order. The run result is a
length-delimited sequence of opcodes and named, typed primitive arguments.
Equality observes only the protected projection. A specialization must retain
every executable argument, including internal controls.
"""


def _env(family):
    return {key: f"(_p {idx})" for idx, key in enumerate(family.domain.parameters)}


def _needs(edge, family):
    return sorted(family.needs | edge.when)


def _visible(catalog, edge, call):
    names = sorted(call.args)
    internal = catalog.basis.primitive(call.op).internal if edge.kind == "equal" else ()
    return [(i, k) for i, k in enumerate(names) if k not in internal]


def _name(edge, family):
    # Endpoint names must unify across specialization chains. A guarded
    # equality has a separate observation type for its particular premise.
    if edge.kind == "specialize":
        return f"family_{family.id[7:]}"
    return f"observed_{edge.id[7:]}_{family.id[7:]}"


def _definition(catalog, edge, family, encode):
    env = _env(family)
    tests = list(encode.conditions(family.domain, env))
    tests.extend(f"_ctx {encode.number(x)}" for x in _needs(edge, family))
    legal = " ∧ ".join([*tests, "True"])
    words = []
    for call in family.calls:
        keys = _visible(catalog, edge, call)
        words.extend([encode.number(call.op), str(len(keys))])
        for _, key in keys:
            words.extend([encode.number(key), encode.render(call.args[key], env)])
    return (
        f"def {_name(edge, family)} : Verified.Family (Nat → Prop) (Nat → Int) (List Int) where\n"
        f"  legal := fun _ctx _p => {legal}\n"
        f"  run := fun _ _p => [{', '.join(words)}]\n"
    )


def _preset(catalog, edge, a, b, encode):
    env = _env(a)
    key = edge.id[7:]
    if edge.kind == "specialize":
        mapped = "0"
        for idx, name in reversed(list(enumerate(b.domain.parameters))):
            value = encode.render(edge.mapping[name], env)
            mapped = f"if _i = {idx} then {value} else {mapped}"
        bind = f"fun _p _i => {mapped}"
    else:
        bind = "id"
    n = len(list(encode.conditions(a.domain, env)))
    proofs = ["_h" + ".2" * i + ".1" for i in range(n + len(_needs(edge, a)))]
    args = " ".join([*env.values(), *proofs[:n]])
    target = []
    if edge.kind == "specialize":
        m = len(list(encode.conditions(b.domain, _env(b))))
        target.extend(f"total_{key}_{j} {args}" for j in range(m))
        target.extend(proofs[n + _needs(edge, a).index(x)] for x in _needs(edge, b))
        total = "True.intro"
        for proof in reversed(target):
            total = f"⟨{proof}, {total}⟩"
    else:
        total = "_h"

    words = []
    for idx, call in enumerate(a.calls):
        words.extend([f"op_{key}_{idx} {args}", "rfl"])
        for j, _ in _visible(catalog, edge, call):
            words.extend(["rfl", f"same_{key}_{idx}_{j} {args}"])
    result = "rfl"
    for proof in reversed(words):
        result = f"Verified.consEq ({proof}) ({result})"
    return (
        f"def bridge_{key} : Verified.Preset {_name(edge, a)} {_name(edge, b)} where\n"
        f"  bind := {bind}\n"
        f"  total := fun _ _p _h => {total}\n"
        f"  exactAt := fun _ _p _h => {result}\n"
    )


def bridges(catalog, selected, encode):
    defined = set()
    for key in selected:
        if key not in catalog.relations:
            continue
        edge = catalog.relations[key]
        a, b = catalog.family(edge.left), catalog.family(edge.right)
        for endpoint in (a, b):
            name = _name(edge, endpoint)
            if name not in defined:
                yield _definition(catalog, edge, endpoint, encode)
                defined.add(name)
        yield _preset(catalog, edge, a, b, encode)
        if edge.kind == "equal":
            yield (
                f"def reverse_{key[7:]} : Verified.Preset {_name(edge, b)} {_name(edge, a)} where\n"
                f"  bind := id\n"
                f"  total := fun _ _ h => h\n"
                f"  exactAt := fun ctx p h => (bridge_{key[7:]}.exactAt ctx p h).symm\n"
            )
        else:
            left, right = (str(int(entry.id[7:], 16)) for entry in (a, b))
            yield (
                f"theorem admit_{key[7:]} (s : Verified.Registry Nat (Nat → Prop) (Nat → Int) (List Int))\n"
                f"    (source : s.active {left} = some {_name(edge, a)})\n"
                f"    (target : s.active {right} = some {_name(edge, b)}) :\n"
                f"    Verified.Admission s (Verified.retire s {left}) :=\n"
                f"  Verified.retire_admissible s {left} {right} (by decide) source target bridge_{key[7:]}\n"
            )

    # The proof term uses the actual chain in this batch. Previous verified
    # batches can compose via the same generic theorem.
    for key in selected:
        edge = catalog.relations.get(key)
        if edge and edge.kind == "specialize":
            following = catalog.presets.get(edge.right)
            if following and following.id in selected:
                yield (
                    f"def compose_{key[7:]} : Verified.Preset {_name(edge, catalog.family(edge.left))} "
                    f"{_name(following, catalog.family(following.right))} :=\n"
                    f"  bridge_{key[7:]}.chain bridge_{following.id[7:]}\n"
                )
