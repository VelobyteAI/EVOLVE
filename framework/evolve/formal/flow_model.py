from dataclasses import dataclass, field

from ..library.data import require
from .flow_solver import Aff


@dataclass
class SymContext:
    family: object
    basis: object
    functions: dict
    children: dict
    param_vars: dict
    bool_params: dict
    atom_defs: dict = field(default_factory=dict)
    counter: int = 0
    guards: list = field(default_factory=list)
    loops: list = field(default_factory=list)
    services: list = field(default_factory=list)
    returns: list = field(default_factory=list)
    called_fns: set = field(default_factory=set)
    steps_budget: int = 8192

    def fresh_atom(self, prefix="v", definition=None):
        self.counter += 1
        atom = (prefix, self.counter)
        if definition is not None:
            self.atom_defs[atom] = definition
        return atom

    def spend(self):
        self.steps_budget -= 1
        require(self.steps_budget >= 0, "Program symbolic verification budget exceeded")


@dataclass
class PathState:
    db: object
    vars: dict
    lens: dict
    empties: set
    map_keys_of: dict
    map_ver: dict
    bool_exprs: dict
    field_atoms: dict
    effects: frozenset = frozenset()
    caps_used: frozenset = frozenset()
    broke: bool = False
    returned: bool = False
    acquired: int = 0
    consumed: int = 0
    rank_decreased: bool = False

    def copy(self):
        return PathState(
            self.db.copy(),
            dict(self.vars),
            dict(self.lens),
            set(self.empties),
            dict(self.map_keys_of),
            dict(self.map_ver),
            dict(self.bool_exprs),
            dict(self.field_atoms),
            self.effects,
            self.caps_used,
            self.broke,
            self.returned,
            self.acquired,
            self.consumed,
            self.rank_decreased,
        )


def _snapshot_db(db, affs):
    atoms = sorted({a for aff in affs for a, _ in aff.terms})
    seen = set(atoms)
    queue = list(atoms)
    relevant_ineqs = []
    while queue:
        cur = queue.pop()
        for rel in (*db.ineqs, *db.neqs):
            if rel not in relevant_ineqs and any(a == cur for a, _ in rel.terms):
                relevant_ineqs.append(rel)
                for a, _ in rel.terms:
                    if a not in seen:
                        seen.add(a)
                        queue.append(a)
    all_atoms = tuple(sorted(seen))
    premises = []
    for a in all_atoms:
        lo, hi = db.bounds.get(a, (None, None))
        if lo is not None:
            premises.append(("le", Aff.lit(lo), Aff.var(a)))
        if hi is not None:
            premises.append(("le", Aff.var(a), Aff.lit(hi)))
    for rel in relevant_ineqs:
        tag = "ne" if rel in db.neqs else "le"
        premises.append((tag, rel, Aff.lit(0)))
    return all_atoms, tuple(premises)


def record_guard(ctx, kind, db, goal_pairs):
    affs = [a for _, x, y in goal_pairs for a in (x, y)]
    atoms, premises = _snapshot_db(db, affs)
    from .flow_state import GuardCheck

    ctx.guards.append(GuardCheck(kind, atoms, premises, tuple(goal_pairs)))


def eval_aff(node, state, ctx):
    op = node.op
    if op == "lit":
        val = node.args[0]
        return Aff.lit(val) if type(val) is int else None
    if op == "var":
        name = node.args[0]
        if name in state.vars:
            return state.vars[name]
        return ctx.param_vars.get(name)
    if op in ("add", "sub", "mul", "div", "mod", "min", "max"):
        a = eval_aff(node.args[0], state, ctx)
        b = eval_aff(node.args[1], state, ctx)
        if a is None or b is None:
            return None
        if op == "add":
            return a.add(b)
        if op == "sub":
            return a.sub(b)
        if op == "mul":
            if a.is_const():
                return b.scale(a.const)
            if b.is_const():
                return a.scale(b.const)
            atom = ctx.fresh_atom("mul")
            return Aff.var(atom)
        if op in ("div", "mod"):
            require(state.db.entails_ne(b, Aff.lit(0)), f"Unproved non-zero divisor for {op}")
            record_guard(ctx, op, state.db, (("ne", b, Aff.lit(0)),))
            if a.is_const() and b.is_const():
                val = a.const // b.const if op == "div" else a.const % b.const
                return Aff.lit(val)
            if b.is_const() and b.const > 0:
                c = b.const
                atom = ctx.fresh_atom(op, (op, a, c))
                if op == "mod":
                    state.db = state.db.with_bound(atom, 0, c - 1)
                else:
                    alo, ahi = state.db.bounds_of(a)
                    lo = None if alo is None else alo // c
                    hi = None if ahi is None else ahi // c
                    state.db = state.db.with_bound(atom, lo, hi)
                    if alo is not None and alo >= 0:
                        state.db = state.db.assume_le_zero(Aff.var(atom).sub(a))
                return Aff.var(atom)
            return Aff.var(ctx.fresh_atom(op))
        if op == "min":
            if state.db.entails_le(a, b):
                return a
            if state.db.entails_le(b, a):
                return b
            atom = ctx.fresh_atom("min", ("min", a, b))
            res = Aff.var(atom)
            state.db = state.db.assume_le_zero(res.sub(a))
            state.db = state.db.assume_le_zero(res.sub(b))
            alo, _ = state.db.bounds_of(a)
            blo, _ = state.db.bounds_of(b)
            if alo is not None and blo is not None and alo >= 0 and blo >= 0:
                state.db = state.db.with_bound(atom, min(alo, blo), None)
            return res
        if op == "max":
            if state.db.entails_le(a, b):
                return b
            if state.db.entails_le(b, a):
                return a
            atom = ctx.fresh_atom("max", ("max", a, b))
            res = Aff.var(atom)
            state.db = state.db.assume_le_zero(a.sub(res))
            state.db = state.db.assume_le_zero(b.sub(res))
            return res
    if op in ("len", "bytes_len"):
        arg = node.args[0]
        if arg.op == "var" and arg.args[0] in state.lens:
            return state.lens[arg.args[0]]
        if arg.op in ("empty_list", "empty_map"):
            return Aff.lit(0)
        if arg.op == "list":
            return Aff.lit(len(arg.args))
        atom = ctx.fresh_atom("len")
        state.db = state.db.with_bound(atom, 0, None)
        return Aff.var(atom)
    if op == "field" and node.args[0].op == "var":
        key = (node.args[0].args[0], node.extra)
        if key not in state.field_atoms:
            state.field_atoms[key] = Aff.var(ctx.fresh_atom("fld"))
        return state.field_atoms[key]
    if op == "if":
        from .flow_cond import assume_cond

        c1 = assume_cond(node.args[0], state, True, ctx)
        c2 = assume_cond(node.args[0], state, False, ctx)
        vals = []
        for branch in c1:
            v = eval_aff(node.args[1], branch, ctx)
            if v is None:
                return None
            vals.append((branch.db, v))
        for branch in c2:
            v = eval_aff(node.args[2], branch, ctx)
            if v is None:
                return None
            vals.append((branch.db, v))
        if all(v == vals[0][1] for _, v in vals):
            return vals[0][1]
        atom = ctx.fresh_atom("ite")
        los = [db.bounds_of(v)[0] for db, v in vals]
        his = [db.bounds_of(v)[1] for db, v in vals]
        lo = min(los) if all(x is not None for x in los) else None
        hi = max(his) if all(x is not None for x in his) else None
        if lo is not None or hi is not None:
            state.db = state.db.with_bound(atom, lo, hi)
        return Aff.var(atom)
    return Aff.var(ctx.fresh_atom("expr"))
