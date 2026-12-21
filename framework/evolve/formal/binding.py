from ..library.data import identity, reference, require
from .composition import finish
from .refinement import Formula


def _step(f, call, selected, primitive, expected, params, available):
    op, point = selected
    f.check(f"{f.number(op)} == {f.number(call.op)}")
    f.check(f"{f.number(primitive.transition)} == {f.number(expected)}")
    f.cover(primitive.needs, available)
    require(call.args.keys() == point.keys(), "Wrong executable control set")
    values = f.literal_row(point)
    f.domain(primitive.controls, values)
    for key, term in call.args.items():
        require(type(point[key]) is term.kind, "Wrong executable control type")
        f.check(f"{f.term(term, params)} == {values[key]}")


def _program(catalog, scope, facts, atoms, active, binaries):
    f = Formula(atoms)
    basis = catalog.basis
    require(scope.snapshot == catalog.id, "Component uses another library")
    require(scope.program == basis.entry and scope.program, "Wrong entry contract")
    require(facts == basis.environment(facts), "Unknown execution fact")
    basis.check_facts(facts)
    f.check(f"0 < {f.number(len(scope.program))}")
    f.check(f"{f.number(len(scope.calls))} == {f.number(len(scope.program))}")
    require(len(scope.calls) == len(scope.program), "Incorrect call count")
    last = frozenset()
    offset = 0
    for choice in scope.choices:
        family = catalog.family(choice.entry)
        require(choice.snapshot == catalog.id, "Stale executable choice")
        require(family.id == choice.entry and choice.entry not in catalog.presets, "Inactive choice")
        require(choice.parameters.keys() == family.domain.parameters.keys(), "Unbound choice")
        env = f.literal_row(family.domain.bind(choice.parameters))
        f.domain(family.domain, env)
        f.cover(family.needs, facts | last)
        for transition, call in zip(family.pattern, family.calls, strict=True):
            require(offset < len(scope.calls), "Unmatched executable call")
            f.check(f"{f.number(transition)} == {f.number(scope.program[offset])}")
            primitive = call.contract(basis)
            _step(f, call, scope.calls[offset], primitive, transition, env, facts | last)
            if call.algorithm:
                key = call.algorithm.id
                require(key in binaries, "Missing selected program binary")
                active[key] = reference(binaries[key])
            last = primitive.emits
            offset += 1
        if family.program:
            cap_basis = catalog.contract(family)
            f.check(f"{f.number(family.program.fingerprint)} == {f.number(family.calls[0].contract(basis).version)}")
            f.check(f"{f.number(family.program.contract)} == {f.number(cap_basis.id)}")
            cap_transitions = {p.transition for p in cap_basis.primitives.values() if p.capability is not None}
            allowed_trans = family.pattern if family.program.mode == "reactive" or family.pattern[0] in cap_transitions else tuple(sorted(cap_transitions))
            for cname in sorted(family.program.summary.used_caps):
                cap_prim = cap_basis.primitive(cname)
                f.cover(cap_prim.needs, facts)
                f.cover([cap_prim.transition], allowed_trans)
            for step in catalog.get(family.id)["plan"]:
                if "use" in step:
                    child = catalog.family(step["use"])
                    f.domain(child.domain, f.mapping(step["args"], family.domain, env))
        f.cover(family.emits, last)
    require(offset == len(scope.calls), "Incomplete executable choice")
    f.cover(scope.facts, last)
    f.cover(last, scope.facts)
    for index, control in scope.locks:
        require(0 <= index < offset and control in scope.calls[index][1], "Missing locked control")
        f.cover([control], scope.calls[index][1])
    return f


def materialize(catalog, plan, contexts, execution, binaries=None):
    scopes = {}
    locations = []
    active = {}
    atoms = {}
    for path, scope in plan.walk():
        require(path in contexts, "Missing execution context")
        facts = frozenset(contexts[path])
        concrete = scope.describe()
        concrete.pop("regions", None)
        key = identity([concrete, sorted(facts)])
        locations.append([list(path), key])
        if key not in scopes:
            scopes[key] = _program(catalog, scope, facts, atoms, active, binaries or {})
    require(len(locations) == len(contexts) and locations, "Wrong execution context count")
    binding = dict(
        plan=plan.id,
        execution=reference(execution),
        snapshot=catalog.id,
        basis=catalog.basis.id,
        locations=locations,
        programs=active,
    )
    return binding, tuple(_sources(scopes, atoms, identity(binding)))


def _sources(scopes, atoms, binding):
    lines = []
    calls = []
    nbytes = 0
    for key, body in scopes.items():
        name = "scope_" + key[7:]
        code = body.body(name)
        call = f"if !{name}() {{ return 1; }}"
        size = len(code.encode()) + len(call)
        if calls and nbytes + size > 230000:
            yield _source(lines, calls, atoms, binding)
            lines, calls, nbytes = [], [], 0
        lines.append(code)
        calls.append(call)
        nbytes += size
    yield _source(lines, calls, atoms, binding)


def _source(lines, calls, atoms, binding):
    table = dict(symbols=atoms, installation=binding)
    name = "install_" + identity(table)[7:]
    validate = f"#[total]\nfn {name}() -> u8\n    ensures {{ result ≡ 0 }}\n{{\n    "
    validate += "\n    ".join([*calls, "0"]) + "\n}\n"
    code = finish(["#![never_panics]", *lines, validate], [f"if {name}() != 0 {{ return 1; }}"])
    return code, table
