from dataclasses import dataclass

from .flow_solver import Aff, FactDB


@dataclass(frozen=True, slots=True)
class CapCheck:
    name: str
    transition: str
    needs: tuple
    effect: str


@dataclass(frozen=True, slots=True)
class ChildCheck:
    alias: str
    family_id: str
    fingerprint: str
    args: object
    needs: tuple
    used_caps: tuple


@dataclass(frozen=True, slots=True)
class GuardCheck:
    kind: str
    atoms: tuple
    premises: tuple
    goals: tuple


@dataclass(frozen=True, slots=True)
class LoopPath:
    atoms: tuple
    premises: tuple
    measure_before: Aff
    measure_after: Aff


@dataclass(frozen=True, slots=True)
class LoopCheck:
    limit: Aff
    limit_atoms: tuple
    limit_premises: tuple
    paths: tuple


@dataclass(frozen=True, slots=True)
class ServiceCheck:
    max_idle: Aff
    idle_atoms: tuple
    idle_premises: tuple
    outcomes: tuple
    has_work_progress: bool
    has_stop: bool


@dataclass(frozen=True, slots=True)
class ReturnCheck:
    in_handles: int
    acquired: int
    consumed: int
    empty_linear_state: bool


@dataclass(frozen=True, slots=True)
class ProgramAnalysis:
    mode: str
    pattern: tuple
    needs: tuple
    caps: tuple
    children: tuple
    linear_regs: tuple
    init_bounds: tuple
    guards: tuple
    loops: tuple
    services: tuple
    returns: tuple
    max_idle_expr: object
    loop_limit_exprs: tuple


def has_handle_type(spec):
    if isinstance(spec, str):
        return False
    tag = spec[0]
    if tag == "handle":
        return True
    if tag in ("option", "list", "move"):
        return has_handle_type(spec[1])
    if tag == "map":
        return has_handle_type(spec[2])
    return any(has_handle_type(v) for v in spec[1].values())


def count_handle_slots(spec):
    if isinstance(spec, str):
        return 0
    tag = spec[0]
    if tag == "handle":
        return 1
    if tag == "record":
        return sum(count_handle_slots(v) for v in spec[1].values())
    if tag == "move":
        return count_handle_slots(spec[1])
    return 1 if has_handle_type(spec) else 0


def init_domain_facts(domain):
    db = FactDB()
    param_vars = {}
    bool_params = {}
    for name, param in domain.parameters.items():
        atom = ("param", name)
        if param.kind is int:
            lo, hi = param.bounds
            db = db.with_bound(atom, lo, hi)
            param_vars[name] = Aff.var(atom)
        elif param.kind is bool:
            db = db.with_bound(atom, 0, 1)
            bool_params[name] = atom
    for cond in domain.conditions:
        nxt = assume_domain_cond(cond, db, param_vars, bool_params, True)
        if nxt is not None:
            db = nxt
    return db, param_vars, bool_params


def eval_domain_aff(expr, param_vars):
    op = expr.op
    if op == "literal":
        val = expr.args[0]
        return Aff.lit(val) if type(val) is int else None
    if op == "get":
        return param_vars.get(expr.args[0])
    if op in ("add", "sub", "mul"):
        a = eval_domain_aff(expr.args[0], param_vars)
        b = eval_domain_aff(expr.args[1], param_vars)
        if a is None or b is None:
            return None
        if op == "add":
            return a.add(b)
        if op == "sub":
            return a.sub(b)
        if a.is_const():
            return b.scale(a.const)
        if b.is_const():
            return a.scale(b.const)
    return None


def assume_domain_cond(expr, db, param_vars, bool_params, truth):
    op = expr.op
    if op == "literal":
        ok = bool(expr.args[0])
        return db if ok == truth else None
    if op == "get" and expr.args[0] in bool_params:
        atom = bool_params[expr.args[0]]
        return db.with_bound(atom, 1, 1) if truth else db.with_bound(atom, 0, 0)
    if op == "all" and truth:
        cur = db
        for arg in expr.args:
            cur = assume_domain_cond(arg, cur, param_vars, bool_params, True)
            if cur is None:
                return None
        return cur
    if op == "any" and not truth:
        cur = db
        for arg in expr.args:
            cur = assume_domain_cond(arg, cur, param_vars, bool_params, False)
            if cur is None:
                return None
        return cur
    if op in ("lt", "le", "eq", "ne"):
        a = eval_domain_aff(expr.args[0], param_vars)
        b = eval_domain_aff(expr.args[1], param_vars)
        if a is None or b is None:
            return db
        if not truth:
            op = {"lt": "le", "le": "lt", "eq": "ne", "ne": "eq"}[op]
            a, b = (b, a) if op in ("lt", "le") else (a, b)
        if op == "lt":
            return db.assume_le_zero(a.sub(b).add(Aff.lit(1)))
        if op == "le":
            return db.assume_le_zero(a.sub(b))
        if op == "eq":
            return db.assume_eq(a, b)
        return db.assume_ne(a, b)
    return db


def collect_modified_targets(stmts, functions):
    regs, locals_mut = set(), set()
    seen_fns = set()

    def scan(block):
        for stmt in block:
            kind = stmt[0]
            if kind == "set":
                regs.add(stmt[1])
            elif kind in ("push_back", "push_front", "pop_front", "pop_at", "map_put", "map_take"):
                regs.add(stmt[1])
                locals_mut.add(stmt[1])
            elif kind == "drain":
                if stmt[1].op == "var":
                    regs.add(stmt[1].args[0])
                    locals_mut.add(stmt[1].args[0])
                scan(stmt[3])
            elif kind in ("if", "match_option"):
                scan(stmt[-2])
                scan(stmt[-1])
            elif kind in ("loop", "service_loop"):
                scan(stmt[-1])
            elif kind == "call" and stmt[1] in functions and stmt[1] not in seen_fns:
                seen_fns.add(stmt[1])
                scan(functions[stmt[1]].body)

    scan(stmts)
    return regs, locals_mut
