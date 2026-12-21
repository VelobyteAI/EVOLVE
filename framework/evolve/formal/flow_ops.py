from ..library.data import require
from .flow_cond import check_expr
from .flow_model import eval_aff
from .flow_solver import Aff


def fresh_var_state(state, name, ty, ctx):
    if ty == "int":
        state.vars[name] = Aff.var(ctx.fresh_atom("var"))
    elif type(ty) is list and ty[0] in ("list", "map") or ty == "bytes":
        atom = ctx.fresh_atom("len")
        state.db = state.db.with_bound(atom, 0, None)
        state.lens[name] = Aff.var(atom)


def elem_type(var_types, name):
    ty = var_types.get(name)
    return ty[1] if type(ty) is list and ty[0] == "list" else "int"


def map_val_type(var_types, name):
    ty = var_types.get(name)
    return ty[2] if type(ty) is list and ty[0] == "map" else None


def invalidate_target(state, target):
    for k in [k for k in state.bool_exprs if target in k]:
        state.bool_exprs.pop(k, None)
    state.field_atoms = {k: v for k, v in state.field_atoms.items() if k[0] != target}


def havoc_targets(state, targets, ctx, tag):
    out = state.copy()
    for name in sorted(targets):
        invalidate_target(out, name)
        if name in out.vars and out.vars[name] is not None:
            out.vars[name] = Aff.var(ctx.fresh_atom(tag))
        if name in out.lens:
            atom = ctx.fresh_atom(tag + "_len")
            out.db = out.db.with_bound(atom, 0, None)
            out.lens[name] = Aff.var(atom)
            out.empties.discard(name)
            out.db.map_has.pop(name, None)
            out.db.map_not_has.pop(name, None)
    return out


def merge_states(states):
    if len(states) <= 1:
        return states
    base = states[0].copy()
    all_atoms = set(base.db.bounds)
    for st in states[1:]:
        all_atoms &= st.db.bounds.keys()
    merged_bounds = {}
    for atom in all_atoms:
        los = [st.db.bounds[atom][0] for st in states]
        his = [st.db.bounds[atom][1] for st in states]
        lo = min(los) if all(x is not None for x in los) else None
        hi = max(his) if all(x is not None for x in his) else None
        if lo is not None or hi is not None:
            merged_bounds[atom] = (lo, hi)
    base.db.bounds = merged_bounds
    common_ineqs = set(base.db.ineqs)
    common_neqs = set(base.db.neqs)
    common_empties = set(base.empties)
    for st in states[1:]:
        common_ineqs &= set(st.db.ineqs)
        common_neqs &= set(st.db.neqs)
        common_empties &= st.empties
        for k, v in st.vars.items():
            if base.vars.get(k) != v:
                base.vars.pop(k, None)
        for k, v in st.lens.items():
            if base.lens.get(k) != v:
                base.lens.pop(k, None)
        base.effects |= st.effects
        base.caps_used |= st.caps_used
        base.rank_decreased = base.rank_decreased and st.rank_decreased
    base.db.ineqs = tuple(sorted(common_ineqs, key=repr))
    base.db.neqs = tuple(sorted(common_neqs, key=repr))
    base.empties = common_empties
    base.db.map_has = {
        m: set.intersection(*(st.db.map_has.get(m, set()) for st in states)) for m in base.db.map_has
    }
    base.db.map_not_has = {
        m: set.intersection(*(st.db.map_not_has.get(m, set()) for st in states)) for m in base.db.map_not_has
    }
    return [base]


def mark_flag(flags, effect):
    if flags is None:
        return None
    stutter, prod, wait, work = flags
    if effect in ("step", "commit", "release"):
        return (False, True, wait, work or effect in ("step", "commit"))
    if effect == "wait":
        return (False, prod, True, work)
    return flags


def run_call(stmt, state, ctx, state_types, var_types, linear_regs, flags, run_block_fn):
    _, target, args, out = stmt
    for expr in args.values():
        check_expr(expr, state, ctx)
    if target in ctx.functions:
        ctx.called_fns.add(target)
        fn = ctx.functions[target]
        sub = state.copy()
        sub.vars = {k: v for k, v in state.vars.items() if k in state_types}
        sub.lens = {k: v for k, v in state.lens.items() if k in state_types}
        sub.empties = {k for k in state.empties if k in state_types}
        sub.bool_exprs = {}
        sub_types = {k: state_types[k][0] for k in state_types}
        for k, expr in args.items():
            sub_types[k] = fn.inputs[k]
            aff = eval_aff(expr, state, ctx)
            if aff is not None:
                sub.vars[k] = aff
            elif expr.op == "var" and expr.args[0] in state.lens:
                sub.lens[k] = state.lens[expr.args[0]]
        _, _, rets = run_block_fn(fn.body, sub, ctx, state_types, sub_types, linear_regs, False, flags)
        require(rets, f"Helper function {target!r} has no return path")
        out_states = []
        for r_st, r_flags in rets:
            res_st = r_st.copy()
            res_st.vars = {k: v for k, v in state.vars.items() if k not in state_types}
            res_st.lens = {k: v for k, v in state.lens.items() if k not in state_types}
            res_st.empties = {k for k in state.empties if k not in state_types}
            for reg in state_types:
                if reg in r_st.vars:
                    res_st.vars[reg] = r_st.vars[reg]
                if reg in r_st.lens:
                    res_st.lens[reg] = r_st.lens[reg]
                if reg in r_st.empties:
                    res_st.empties.add(reg)
            if out is not None:
                var_types[out] = fn.output
                fresh_var_state(res_st, out, fn.output, ctx)
            out_states.append((res_st, r_flags))
        return out_states, [], []
    child = ctx.children[target].program
    nxt = state.copy()
    nxt.effects |= child.summary.used_effects
    nxt.caps_used |= child.summary.used_caps
    if out is not None:
        var_types[out] = child.output
        fresh_var_state(nxt, out, child.output, ctx)
    nflags = flags
    for eff in child.summary.used_effects:
        nflags = mark_flag(nflags, eff)
    return [(nxt, nflags)], [], []
