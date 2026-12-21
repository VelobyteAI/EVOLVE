from ..library.data import require
from .flow_cond import check_expr
from .flow_exec import run_block
from .flow_model import PathState, SymContext, _snapshot_db, eval_aff
from .flow_ops import fresh_var_state, havoc_targets, merge_states
from .flow_solver import MAX_IDLE_LIMIT, MAX_LOOP_LIMIT, Aff
from .flow_state import (
    CapCheck,
    ChildCheck,
    LoopCheck,
    LoopPath,
    ProgramAnalysis,
    ReturnCheck,
    ServiceCheck,
    collect_modified_targets,
    has_handle_type,
    init_domain_facts,
)


def _uses_map_take(stmts, map_name, var_name):
    took, put = False, False
    for stmt in stmts:
        kind = stmt[0]
        if kind == "map_take" and stmt[1] == map_name and stmt[2].op == "var" and stmt[2].args[0] == var_name:
            took = True
        elif kind == "map_put" and stmt[1] == map_name:
            put = True
        elif kind in ("if", "match_option"):
            t1, p1 = _uses_map_take(stmt[-2], map_name, var_name)
            t2, p2 = _uses_map_take(stmt[-1], map_name, var_name)
            took = took or (t1 and t2)
            put = put or p1 or p2
        elif kind in ("loop", "drain"):
            _, p1 = _uses_map_take(stmt[-1], map_name, var_name)
            put = put or p1
    return took, put


def run_drain(stmt, state, ctx, state_types, var_types, linear_regs, flags):
    _, list_expr, var, body = stmt
    check_expr(list_expr, state, ctx)
    xs_len = eval_aff(type(list_expr)("len", (list_expr,)), state, ctx)
    mod_regs, mod_locals = collect_modified_targets(body, ctx.functions)
    is_state_reg = list_expr.op == "var" and list_expr.args[0] in state_types
    map_cleared = None
    if list_expr.op == "var" and list_expr.args[0] in state.map_keys_of:
        mname, mver = state.map_keys_of[list_expr.args[0]]
        if state.map_ver.get(mname, 0) == mver:
            took, put = _uses_map_take(body, mname, var)
            if took and not put:
                map_cleared = mname
    out_states, ret_states = [], []
    if not state.db.entails_lt(Aff.lit(0), xs_len):
        st0 = state.copy()
        if is_state_reg:
            reg = list_expr.args[0]
            st0.lens[reg] = Aff.lit(0)
            st0.empties.add(reg)
        if map_cleared:
            st0.lens[map_cleared] = Aff.lit(0)
            st0.empties.add(map_cleared)
        out_states.append((st0, flags))
    if not state.db.entails_eq(xs_len, Aff.lit(0)):
        st1 = state.copy()
        if is_state_reg:
            reg = list_expr.args[0]
            st1.lens[reg] = Aff.lit(0)
            st1.empties.add(reg)
        havoc_targets_set = (mod_regs | mod_locals) - ({list_expr.args[0]} if is_state_reg else set())
        st1 = havoc_targets(st1, havoc_targets_set, ctx, "drn")
        st1.vars[var] = Aff.var(ctx.fresh_atom("elem"))
        f_b, _, r_b = run_block(body, st1, ctx, state_types, dict(var_types), linear_regs, False, flags)
        ret_states.extend(r_b)
        for end_st, end_flags in f_b:
            if is_state_reg and list_expr.args[0] not in mod_regs:
                end_st.lens[list_expr.args[0]] = Aff.lit(0)
                end_st.empties.add(list_expr.args[0])
            if map_cleared:
                end_st.lens[map_cleared] = Aff.lit(0)
                end_st.empties.add(map_cleared)
            out_states.append((end_st, end_flags))
    return out_states, [], ret_states


def run_loop(stmt, state, ctx, state_types, var_types, linear_regs, is_root, flags):
    _, limit_expr, measure_expr, body = stmt
    check_expr(limit_expr, state, ctx)
    check_expr(measure_expr, state, ctx)
    lim = eval_aff(limit_expr, state, ctx)
    require(
        lim is not None
        and state.db.entails_le(Aff.lit(0), lim)
        and state.db.entails_le(lim, Aff.lit(MAX_LOOP_LIMIT)),
        "Unproved loop limit in [0, 10000]",
    )
    latoms, lprem = _snapshot_db(state.db, [lim])
    if not state.db.entails_eq(lim, Aff.lit(0)):
        entry_m = eval_aff(measure_expr, state, ctx)
        require(entry_m is not None and state.db.entails_le(Aff.lit(0), entry_m), "Unproved non-negative loop measure at entry")
    mod_regs, mod_locals = collect_modified_targets(body, ctx.functions)
    loop_st = havoc_targets(state, mod_regs | mod_locals, ctx, "lp")
    m_before = eval_aff(measure_expr, loop_st, ctx)
    require(m_before is not None, "Loop measure must be affine/integer")
    f_b, b_b, r_b = run_block(body, loop_st, ctx, state_types, dict(var_types), linear_regs, is_root, flags)
    loop_paths = []
    for end_st, _ in f_b:
        m_after = eval_aff(measure_expr, end_st, ctx)
        require(m_after is not None, "Post-loop measure must be integer")
        require(end_st.db.entails_le(Aff.lit(0), m_before), "Loop measure may be negative")
        require(end_st.db.entails_lt(m_after, m_before), "Loop measure failed to strictly decrease on path")
        require(end_st.db.entails_le(Aff.lit(0), m_after), "Post-loop measure may be negative")
        patoms, pprem = _snapshot_db(end_st.db, [m_before, m_after])
        loop_paths.append(LoopPath(patoms, pprem, m_before, m_after))
    ctx.loops.append(LoopCheck(lim, latoms, lprem, tuple(loop_paths)))
    post = havoc_targets(state, mod_regs | mod_locals, ctx, "postlp")
    for s, fl in [*f_b, *b_b]:
        post.effects |= s.effects
        post.caps_used |= s.caps_used
        if flags is not None and fl is not None:
            flags = (flags[0] and fl[0], flags[1] or fl[1], flags[2] or fl[2], flags[3] or fl[3])
    return [(post, flags)], [], r_b


def run_service_loop(stmt, state, ctx, state_types, var_types, linear_regs, is_root):
    _, max_idle_expr, body = stmt
    check_expr(max_idle_expr, state, ctx)
    idle_aff = eval_aff(max_idle_expr, state, ctx)
    require(
        idle_aff is not None
        and state.db.entails_le(Aff.lit(1), idle_aff)
        and state.db.entails_le(idle_aff, Aff.lit(MAX_IDLE_LIMIT)),
        "Unproved service_loop max_idle in [1, 64]",
    )
    iatoms, iprem = _snapshot_db(state.db, [idle_aff])
    mod_regs, mod_locals = collect_modified_targets(body, ctx.functions)
    body_st = havoc_targets(state, mod_regs | mod_locals, ctx, "srv")
    f_b, b_b, r_b = run_block(
        body, body_st, ctx, state_types, dict(var_types), linear_regs, is_root, (True, False, False, False)
    )
    outcomes = set()
    has_work_progress = False
    has_stop = bool(b_b) or bool(r_b)
    if has_stop:
        outcomes.add("stop")
    for _, end_flags in f_b:
        stutter, prod, wait, work = end_flags
        require(not stutter, "Reactive service_loop has an unguarded stuttering path")
        if prod:
            outcomes.add("progress")
        if wait:
            outcomes.add("waitReady")
        if work:
            has_work_progress = True
    for _, end_flags in b_b:
        if end_flags and end_flags[3]:
            has_work_progress = True
    require(has_stop, "Reactive service_loop has no break exit path")
    require(has_work_progress, "Reactive service_loop has no work-advancing step/commit path")
    ctx.services.append(ServiceCheck(idle_aff, iatoms, iprem, tuple(sorted(outcomes)), has_work_progress, has_stop))
    post_states = [(st, None) for st, _ in b_b]
    if len(post_states) > 4:
        post_states = [(s, None) for s in merge_states([s for s, _ in post_states])]
    return post_states, [], r_b


def verify_program(family, raw, catalog=None):
    prog = family.program
    require(prog is not None, "Expected program construction")
    require(catalog is not None, "Catalog required for program verification")
    basis = catalog.contract(family)
    require(prog.contract == basis.id, "Program contract mismatch")
    cap_transitions = {p.transition for p in basis.primitives.values() if p.capability is not None}
    allowed_trans = set(family.pattern) if prog.mode == "reactive" or family.pattern[0] in cap_transitions else cap_transitions
    caps = []
    for cname in sorted(prog.summary.used_caps):
        prim = basis.primitive(cname)
        require(prim.capability is not None, f"Primitive {cname!r} lacks capability signature")
        require(prim.needs <= family.needs, f"Capability {cname!r} requires {sorted(prim.needs - family.needs)}")
        require(
            prim.transition in allowed_trans,
            f"Capability {cname!r} transition {prim.transition!r} outside {sorted(allowed_trans)}",
        )
        caps.append(CapCheck(cname, prim.transition, tuple(sorted(prim.needs)), prim.capability.effect))
    plan = raw["plan"]
    children = []
    for step in plan[:-1]:
        alias, ref = step["as"], step["use"]
        child_prog = prog.children[alias].program
        child_fam = catalog.family(ref)
        require(child_fam.program == child_prog, "Child family mismatch")
        require(basis.environment(child_fam.needs) <= family.needs, "Child needs exceed parent")
        children.append(
            ChildCheck(
                alias,
                ref,
                child_prog.fingerprint,
                step["args"],
                tuple(sorted(child_fam.needs)),
                tuple(sorted(child_prog.summary.used_caps)),
            )
        )
    db, param_vars, bool_params = init_domain_facts(family.domain)
    ctx = SymContext(family, basis, dict(prog.spec.functions), dict(prog.children), param_vars, bool_params)
    state_types = dict(prog.spec.state)
    linear_regs = tuple(sorted(r for r, (ty, _) in state_types.items() if has_handle_type(ty)))
    init_state = PathState(db, dict(param_vars), {}, set(), {}, {}, {}, {})
    init_bounds = []
    for reg, (ty, init_expr) in sorted(state_types.items()):
        check_expr(init_expr, init_state, ctx)
        if ty == "int":
            aff = eval_aff(init_expr, init_state, ctx)
            init_state.vars[reg] = aff
            init_bounds.append((reg, aff))
        elif type(ty) is list and ty[0] in ("list", "map") or ty == "bytes":
            init_state.lens[reg] = Aff.lit(0)
            init_state.empties.add(reg)
    var_types = {reg: ty for reg, (ty, _) in state_types.items()}
    for k, ty in prog.spec.inputs.items():
        var_types[k] = ty
        fresh_var_state(init_state, k, ty, ctx)
    f_out, b_out, r_out = run_block(
        prog.spec.body, init_state, ctx, state_types, dict(var_types), linear_regs, True, None
    )
    require(not f_out and not b_out and r_out, "Program must return on all paths")
    for fname, fn in prog.spec.functions.items():
        if fname not in ctx.called_fns:
            fstate = havoc_targets(init_state, set(state_types), ctx, "fn")
            ftypes = {reg: ty for reg, (ty, _) in state_types.items()}
            for k, ty in fn.inputs.items():
                ftypes[k] = ty
                fresh_var_state(fstate, k, ty, ctx)
            ff, fb, fr = run_block(fn.body, fstate, ctx, state_types, ftypes, linear_regs, False, None)
            require(not ff and not fb and fr, f"Function {fname!r} must return on all paths")
    max_idle_expr = None
    loop_limits = []

    def _collect_meta(stmts):
        nonlocal max_idle_expr
        for s in stmts:
            if s[0] == "service_loop":
                max_idle_expr = s[1]
                _collect_meta(s[2])
            elif s[0] == "loop":
                loop_limits.append(s[1])
                _collect_meta(s[3])
            elif s[0] in ("if", "match_option"):
                _collect_meta(s[-2])
                _collect_meta(s[-1])
            elif s[0] == "drain":
                _collect_meta(s[3])

    _collect_meta(prog.spec.body)
    return ProgramAnalysis(
        prog.mode,
        tuple(sorted(allowed_trans)),
        tuple(sorted(family.needs)),
        tuple(caps),
        tuple(children),
        linear_regs,
        tuple(init_bounds),
        tuple(ctx.guards),
        tuple(ctx.loops),
        tuple(ctx.services),
        tuple(ctx.returns),
        max_idle_expr,
        tuple(loop_limits),
    )
