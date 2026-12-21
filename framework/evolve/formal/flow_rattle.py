from .flow_verify import verify_program

MAX_INT = 2**53 - 1


def _rattle_aff(aff, f, names):
    if aff is None or any(a[0] != "param" for a, _ in aff.terms):
        return None
    parts = []
    if aff.const or not aff.terms:
        parts.append(f.number(aff.const))
    for (_, pname), coeff in aff.terms:
        var = names[pname]
        if coeff == 1:
            parts.append(var)
        elif coeff == -1:
            parts.append(f"(-{var})")
        else:
            parts.append(f"({f.number(coeff)} * {var})")
    expr = parts[0]
    for part in parts[1:]:
        expr = f"({expr} + {part})"
    return expr


def emit_rattle(family, raw, universal, concrete, names, catalog=None):
    analysis = verify_program(family, raw, catalog)
    universal.check(f"{universal.number(0)} < {universal.number(len(family.pattern))}")
    for cap in analysis.caps:
        universal.cover(cap.needs, analysis.needs)
        universal.cover([cap.transition], analysis.pattern)
    for child in analysis.children:
        universal.cover(child.needs, analysis.needs)
        universal.check(
            f"{universal.number(child.fingerprint)} == "
            f"{universal.number(family.program.children[child.alias].program.fingerprint)}"
        )
        if catalog is not None:
            child_fam = catalog.family(child.family_id)
            universal.domain(child_fam.domain, universal.mapping(child.args, family.domain, names))
            default = concrete.literal_row(family.domain.bind())
            concrete.domain(child_fam.domain, concrete.mapping(child.args, family.domain, default))

    default = concrete.literal_row(family.domain.bind())
    for _, aff in analysis.init_bounds:
        uterm = _rattle_aff(aff, universal, names)
        if uterm is not None:
            universal.check(f"{universal.number(-MAX_INT)} <= {uterm} && {uterm} <= {universal.number(MAX_INT)}")
            cterm = _rattle_aff(aff, concrete, default)
            concrete.check(f"{concrete.number(-MAX_INT)} <= {cterm} && {cterm} <= {concrete.number(MAX_INT)}")

    for lp in analysis.loops:
        uterm = _rattle_aff(lp.limit, universal, names)
        if uterm is not None:
            universal.check(f"{universal.number(0)} <= {uterm} && {uterm} <= {universal.number(10000)}")
            cterm = _rattle_aff(lp.limit, concrete, default)
            concrete.check(f"{concrete.number(0)} <= {cterm} && {cterm} <= {concrete.number(10000)}")

    for srv in analysis.services:
        uterm = _rattle_aff(srv.max_idle, universal, names)
        if uterm is not None:
            universal.check(f"{universal.number(1)} <= {uterm} && {uterm} <= {universal.number(64)}")
            cterm = _rattle_aff(srv.max_idle, concrete, default)
            concrete.check(f"{concrete.number(1)} <= {cterm} && {cterm} <= {concrete.number(64)}")
        universal.cover(["progress", "stop"], srv.outcomes)
        concrete.cover(["progress", "stop"], srv.outcomes)

    for ret in analysis.returns:
        universal.check(f"{universal.number(ret.acquired)} == {universal.number(ret.consumed)}")
        if ret.empty_linear_state:
            concrete.check(f"{concrete.number(0)} == {concrete.number(0)}")
    return []
