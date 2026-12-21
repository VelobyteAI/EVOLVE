from ..library.data import require
from .flow_model import eval_aff, record_guard
from .flow_solver import Aff


def check_expr(node, state, ctx):
    op = node.op
    if op in ("lit", "var", "none", "empty_list", "empty_map"):
        return
    if op == "if":
        check_expr(node.args[0], state, ctx)
        for st in assume_cond(node.args[0], state, True, ctx):
            check_expr(node.args[1], st, ctx)
        for st in assume_cond(node.args[0], state, False, ctx):
            check_expr(node.args[2], st, ctx)
        return
    for arg in node.args:
        check_expr(arg, state, ctx)
    if op == "at":
        xs_len = eval_aff(type(node)("len", (node.args[0],)), state, ctx)
        idx = eval_aff(node.args[1], state, ctx)
        require(idx is not None and xs_len is not None, "Non-integer index or length")
        require(state.db.entails_le(Aff.lit(0), idx), "Unproved lower index bound for at")
        require(state.db.entails_lt(idx, xs_len), "Unproved upper index bound for at")
        record_guard(ctx, "at", state.db, (("le", Aff.lit(0), idx), ("lt", idx, xs_len)))
    elif op == "slice":
        xs_len = eval_aff(type(node)("len", (node.args[0],)), state, ctx)
        s = eval_aff(node.args[1], state, ctx)
        e = eval_aff(node.args[2], state, ctx)
        require(s is not None and e is not None and xs_len is not None, "Invalid slice bounds")
        require(state.db.entails_le(Aff.lit(0), s), "Unproved slice start bound")
        require(state.db.entails_le(s, e), "Unproved slice order")
        require(state.db.entails_le(e, xs_len), "Unproved slice end bound")
        record_guard(ctx, "slice", state.db, (("le", Aff.lit(0), s), ("le", s, e), ("le", e, xs_len)))
    elif op == "map_get":
        m = node.args[0]
        require(m.op == "var", "map_get requires map variable")
        k = key_repr(node.args[1], state, ctx)
        require(k is not None and k in state.db.map_has.get(m.args[0], ()), "Unproved map_has for map_get")
    elif op in ("div", "mod"):
        eval_aff(node, state, ctx)


def key_repr(node, state, ctx):
    if node.op == "lit":
        return ("lit", node.args[0])
    aff = eval_aff(node, state, ctx)
    if aff is not None:
        return ("aff", aff)
    if node.op == "var":
        return ("sym", node.args[0])
    return None


def assume_cond(node, state, truth, ctx):
    op = node.op
    if op == "lit" and type(node.args[0]) is bool:
        return [state.copy()] if node.args[0] == truth else []
    if op == "var":
        name = node.args[0]
        if name in state.bool_exprs:
            return assume_cond(state.bool_exprs[name], state, truth, ctx)
        if name in ctx.bool_params:
            atom = ctx.bool_params[name]
            nxt_db = state.db.with_bound(atom, 1, 1) if truth else state.db.with_bound(atom, 0, 0)
            if nxt_db is None:
                return []
            nxt = state.copy()
            nxt.db = nxt_db
            return [nxt]
        prev = state.db.bool_val.get(name)
        if prev is not None:
            return [state.copy()] if prev == truth else []
        nxt = state.copy()
        nxt.db.bool_val[name] = truth
        return [nxt]
    if op == "not":
        return assume_cond(node.args[0], state, not truth, ctx)
    if (op == "and" and truth) or (op == "or" and not truth):
        cur = [state.copy()]
        for arg in node.args:
            nxt = []
            for st in cur:
                nxt.extend(assume_cond(arg, st, truth, ctx))
            cur = nxt
            if len(cur) > 8:
                return [state.copy()]
        return cur
    if (op == "or" and truth) or (op == "and" and not truth):
        if len(node.args) > 4:
            return [state.copy()]
        out = []
        rem = [state.copy()]
        for arg in node.args:
            next_rem = []
            for st in rem:
                out.extend(assume_cond(arg, st, truth, ctx))
                next_rem.extend(assume_cond(arg, st, not truth, ctx))
            rem = next_rem
            if len(out) > 8 or len(rem) > 8:
                return [state.copy()]
        return out
    if op in ("lt", "le", "eq", "ne"):
        a = eval_aff(node.args[0], state, ctx)
        b = eval_aff(node.args[1], state, ctx)
        if a is None or b is None:
            return [state.copy()]
        eff_op = op if truth else {"lt": "le", "le": "lt", "eq": "ne", "ne": "eq"}[op]
        if not truth and eff_op in ("lt", "le"):
            a, b = b, a
        nxt = state.copy()
        if eff_op == "lt":
            nxt.db = nxt.db.assume_le_zero(a.sub(b).add(Aff.lit(1)))
        elif eff_op == "le":
            nxt.db = nxt.db.assume_le_zero(a.sub(b))
        elif eff_op == "eq":
            nxt.db = nxt.db.assume_eq(a, b)
            for side, other in ((node.args[0], b), (node.args[1], a)):
                if side.op == "len" and side.args[0].op == "var" and other == Aff.lit(0):
                    nxt.empties.add(side.args[0].args[0])
        else:
            nxt.db = nxt.db.assume_ne(a, b)
        return [nxt] if nxt.db is not None else []
    if op == "map_has" and node.args[0].op == "var":
        k = key_repr(node.args[1], state, ctx)
        if k is None:
            return [state.copy()]
        m = node.args[0].args[0]
        if truth and k in state.db.map_not_has.get(m, ()):
            return []
        if not truth and k in state.db.map_has.get(m, ()):
            return []
        nxt = state.copy()
        if truth:
            nxt.db.map_has.setdefault(m, set()).add(k)
        else:
            nxt.db.map_not_has.setdefault(m, set()).add(k)
        return [nxt]
    if op == "is_some" and node.args[0].op == "var":
        v = node.args[0].args[0]
        if truth and v in state.db.is_none:
            return []
        if not truth and v in state.db.is_some:
            return []
        nxt = state.copy()
        (nxt.db.is_some if truth else nxt.db.is_none).add(v)
        return [nxt]
    return [state.copy()]
