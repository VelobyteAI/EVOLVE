from ..library.data import Invalid, require
from .flow_cond import assume_cond, check_expr, key_repr
from .flow_model import eval_aff, record_guard
from .flow_ops import (
    elem_type,
    fresh_var_state,
    invalidate_target,
    map_val_type,
    mark_flag,
    merge_states,
    run_call,
)
from .flow_solver import Aff
from .flow_state import ReturnCheck, has_handle_type


def run_block(stmts, state, ctx, state_types, var_types, linear_regs, is_root, iter_flags=None):
    states = [(state, iter_flags)]
    broke_out, returned_out = [], []
    for stmt in stmts:
        ctx.spend()
        next_states = []
        for cur, flags in states:
            f_next, b_next, r_next = _run_stmt(
                stmt, cur, ctx, state_types, var_types, linear_regs, is_root, flags
            )
            next_states.extend(f_next)
            broke_out.extend(b_next)
            returned_out.extend(r_next)
        if len(next_states) > 8:
            merged = merge_states([s for s, _ in next_states])
            if fl := [f for _, f in next_states]:
                next_states = [
                    (
                        merged[0],
                        (
                            any(x[0] for x in fl),
                            any(x[1] for x in fl),
                            any(x[2] for x in fl),
                            any(x[3] for x in fl),
                        ),
                    )
                ]
            else:
                next_states = [(merged[0], None)]
        states = next_states
        if not states:
            break
    return states, broke_out, returned_out


def _run_stmt(stmt, state, ctx, state_types, var_types, linear_regs, is_root, flags):
    kind = stmt[0]
    if kind == "let":
        _, name, expr = stmt
        check_expr(expr, state, ctx)
        nxt = state.copy()
        if expr.op == "map_keys" and expr.args[0].op == "var":
            mname = expr.args[0].args[0]
            nxt.map_keys_of[name] = (mname, nxt.map_ver.get(mname, 0))
            nxt.lens[name] = nxt.lens.get(mname, Aff.var(ctx.fresh_atom("klen")))
        elif expr.op in ("empty_list", "empty_map"):
            nxt.lens[name] = Aff.lit(0)
            nxt.empties.add(name)
            var_types[name] = ["map", expr.extra[0], expr.extra[1]] if expr.op == "empty_map" else ["list", expr.extra]
        elif expr.op == "list":
            nxt.lens[name] = Aff.lit(len(expr.args))
            var_types[name] = ["list", expr.extra]
            if not expr.args:
                nxt.empties.add(name)
        elif expr.op == "slice":
            s, e = eval_aff(expr.args[1], nxt, ctx), eval_aff(expr.args[2], nxt, ctx)
            if s is not None and e is not None:
                nxt.lens[name] = e.sub(s)
        else:
            aff = eval_aff(expr, nxt, ctx)
            if aff is not None:
                nxt.vars[name] = aff
            if expr.op in ("eq", "ne", "lt", "le", "and", "or", "not", "map_has", "is_some"):
                nxt.bool_exprs[name] = expr
        return [(nxt, flags)], [], []
    if kind == "set":
        _, reg, expr = stmt
        check_expr(expr, state, ctx)
        nxt = state.copy()
        invalidate_target(nxt, reg)
        val = eval_aff(expr, nxt, ctx)
        if val is not None:
            nxt.vars[reg] = val
        return [(nxt, flags)], [], []
    if kind in ("push_back", "push_front"):
        _, target, expr = stmt
        check_expr(expr, state, ctx)
        nxt = state.copy()
        invalidate_target(nxt, target)
        nxt.empties.discard(target)
        nxt.lens[target] = nxt.lens.get(target, Aff.lit(0)).add(Aff.lit(1))
        return [(nxt, flags)], [], []
    if kind in ("pop_front", "pop_at"):
        target = stmt[1]
        old_l = state.lens.get(target)
        require(old_l is not None and state.db.entails_lt(Aff.lit(0), old_l), f"Unproved non-empty {kind} on {target!r}")
        goals = [("lt", Aff.lit(0), old_l)]
        if kind == "pop_at":
            check_expr(stmt[2], state, ctx)
            idx = eval_aff(stmt[2], state, ctx)
            require(
                idx is not None and state.db.entails_le(Aff.lit(0), idx) and state.db.entails_lt(idx, old_l),
                f"Unproved index bounds for pop_at on {target!r}",
            )
            goals.extend([("le", Aff.lit(0), idx), ("lt", idx, old_l)])
        record_guard(ctx, kind, state.db, goals)
        nxt = state.copy()
        invalidate_target(nxt, target)
        new_l = old_l.sub(Aff.lit(1))
        nxt.lens[target] = new_l
        if nxt.db.entails_eq(new_l, Aff.lit(0)):
            nxt.empties.add(target)
        fresh_var_state(nxt, stmt[-1], elem_type(var_types, target), ctx)
        return [(nxt, flags)], [], []
    if kind == "map_put":
        _, target, key_expr, val_expr = stmt
        check_expr(key_expr, state, ctx)
        check_expr(val_expr, state, ctx)
        k = key_repr(key_expr, state, ctx)
        val_ty = map_val_type(var_types, target)
        if val_ty is not None and has_handle_type(val_ty):
            ok = target in state.empties or (k is not None and k in state.db.map_not_has.get(target, ()))
            require(ok, f"Linear map_put on {target!r} may overwrite live handle")
        nxt = state.copy()
        invalidate_target(nxt, target)
        nxt.empties.discard(target)
        nxt.map_ver[target] = nxt.map_ver.get(target, 0) + 1
        old_l = nxt.lens.get(target, Aff.lit(0))
        if k is not None and (target in state.empties or k in state.db.map_not_has.get(target, ())):
            nxt.lens[target] = old_l.add(Aff.lit(1))
        else:
            atom = ctx.fresh_atom("mlen")
            nxt.db = nxt.db.with_bound(atom, 0, None)
            nxt.db = nxt.db.assume_le_zero(old_l.sub(Aff.var(atom)))
            nxt.lens[target] = Aff.var(atom)
        if k is not None:
            nxt.db.map_not_has.get(target, set()).discard(k)
            nxt.db.map_has.setdefault(target, set()).add(k)
        return [(nxt, flags)], [], []
    if kind == "map_take":
        _, target, key_expr, out = stmt
        check_expr(key_expr, state, ctx)
        k = key_repr(key_expr, state, ctx)
        nxt = state.copy()
        invalidate_target(nxt, target)
        old_l = nxt.lens.get(target, Aff.lit(0))
        if k is not None and k in nxt.db.map_has.get(target, ()):
            nxt.lens[target] = old_l.sub(Aff.lit(1))
        elif not (k is not None and k in nxt.db.map_not_has.get(target, ())):
            atom = ctx.fresh_atom("tlen")
            nxt.db = nxt.db.with_bound(atom, 0, None)
            nxt.db = nxt.db.assume_le_zero(Aff.var(atom).sub(old_l))
            nxt.lens[target] = Aff.var(atom)
        if k is not None:
            nxt.db.map_has.get(target, set()).discard(k)
            nxt.db.map_not_has.setdefault(target, set()).add(k)
        if nxt.db.entails_eq(nxt.lens[target], Aff.lit(0)):
            nxt.empties.add(target)
        val_ty = map_val_type(var_types, target)
        if val_ty is not None:
            var_types[out] = ["option", val_ty]
        return [(nxt, flags)], [], []
    if kind == "unpack":
        check_expr(stmt[1], state, ctx)
        nxt = state.copy()
        for _, local_name in stmt[2]:
            nxt.vars[local_name] = Aff.var(ctx.fresh_atom("unp"))
        return [(nxt, flags)], [], []
    if kind == "drop_empty":
        target = stmt[1]
        l = state.lens.get(target)
        ok = target in state.empties or (l is not None and state.db.entails_eq(l, Aff.lit(0)))
        require(ok, f"Unproved emptiness for drop_empty on {target!r}")
        if l is not None:
            record_guard(ctx, "drop_empty", state.db, (("eq", l, Aff.lit(0)),))
        return [(state.copy(), flags)], [], []
    if kind == "if":
        _, cond, then_b, else_b = stmt
        check_expr(cond, state, ctx)
        f_all, b_all, r_all = [], [], []
        for branch_truth, blk in ((True, then_b), (False, else_b)):
            for st in assume_cond(cond, state, branch_truth, ctx):
                f, b, r = run_block(blk, st, ctx, state_types, dict(var_types), linear_regs, is_root, flags)
                f_all.extend(f)
                b_all.extend(b)
                r_all.extend(r)
        return f_all, b_all, r_all
    if kind == "match_option":
        _, expr, var, some_b, none_b = stmt
        check_expr(expr, state, ctx)
        s_ok = not (expr.op == "var" and expr.args[0] in state.db.is_none)
        n_ok = not (expr.op == "var" and expr.args[0] in state.db.is_some)
        f_all, b_all, r_all = [], [], []
        if s_ok:
            st = state.copy()
            opt_ty = var_types.get(expr.args[0]) if expr.op == "var" else None
            inner = opt_ty[1] if type(opt_ty) is list and opt_ty[0] == "option" else "int"
            sub_types = dict(var_types)
            sub_types[var] = inner
            fresh_var_state(st, var, inner, ctx)
            f, b, r = run_block(some_b, st, ctx, state_types, sub_types, linear_regs, is_root, flags)
            f_all.extend(f)
            b_all.extend(b)
            r_all.extend(r)
        if n_ok:
            f, b, r = run_block(none_b, state.copy(), ctx, state_types, dict(var_types), linear_regs, is_root, flags)
            f_all.extend(f)
            b_all.extend(b)
            r_all.extend(r)
        return f_all, b_all, r_all
    if kind == "break":
        return [], [(state.copy(), flags)], []
    if kind == "return":
        check_expr(stmt[1], state, ctx)
        if is_root:
            for reg in linear_regs:
                l = state.lens.get(reg)
                ok = reg in state.empties or (l is not None and state.db.entails_eq(l, Aff.lit(0)))
                require(ok, f"Linear state register {reg!r} may remain non-empty on return")
            ctx.returns.append(ReturnCheck(0, state.acquired, state.consumed, True))
        return [], [], [(state.copy(), flags)]
    if kind == "cap":
        _, cap_name, args, out = stmt
        for expr in args.values():
            check_expr(expr, state, ctx)
        cap = ctx.basis.primitive(cap_name).capability
        nxt = state.copy()
        nxt.effects |= {cap.effect}
        nxt.caps_used |= {cap_name}
        if out is not None:
            var_types[out] = cap.output
            fresh_var_state(nxt, out, cap.output, ctx)
        return [(nxt, mark_flag(flags, cap.effect))], [], []
    if kind == "call":
        return run_call(stmt, state, ctx, state_types, var_types, linear_regs, flags, run_block)
    from .flow_verify import run_drain, run_loop, run_service_loop

    if kind == "drain":
        return run_drain(stmt, state, ctx, state_types, var_types, linear_regs, flags)
    if kind == "loop":
        return run_loop(stmt, state, ctx, state_types, var_types, linear_regs, is_root, flags)
    if kind == "service_loop":
        return run_service_loop(stmt, state, ctx, state_types, var_types, linear_regs, is_root)
    raise Invalid(f"Unsupported statement {kind!r}")
