from ..data import require
from .calls import ProgramCheck, check_invoke, function_order
from .infer import infer_expr
from .types import has_handle, strip_move, type_eq

MAX_LOOP_LIMIT = 10000


def _param_type(param):
    if param.kind is bool:
        return "bool"
    return "int" if param.kind is int else "symbol"


class Checker:
    def __init__(self, spec, domain, basis, children, facts, child_params=()):
        self.spec = spec
        self.domain = domain
        self.basis = basis
        self.children = children
        self.facts = facts
        self.params = {k: _param_type(v) for k, v in domain.parameters.items()}
        self.state_types = {k: ty for k, (ty, _) in spec.state.items()}
        self.used_params = set(child_params)
        self.used_caps = set()
        self.used_effects = set()
        self.used_children = set()
        self.used_state = set()
        self.fn_productive = {}
        self.fn_emits = {}
        self.has_service_loop = False
        self.in_service_loop = False

    def _expr(self, node, env, live, *, move=False):
        return infer_expr(self, node, env, live, move=move, borrowed=set())

    def _join(self, left, right, live, facts, idx, total):
        (rt, bt, pt, lt, ft), (re, be, pe, le, fe) = left, right
        prod = pt or pe
        if (rt or bt) and (re or be):
            require(idx == total - 1, "Unreachable code after terminating branches")
            return True, (rt and re, bt or be, prod)
        if rt or bt:
            live.clear()
            live.update(le)
            facts.clear()
            facts.update(fe)
        elif re or be:
            live.clear()
            live.update(lt)
            facts.clear()
            facts.update(ft)
        else:
            require(lt == le, "Branches leak or mismatch linear handles")
            live.clear()
            live.update(lt)
            facts.clear()
            facts.update(ft & fe)
        return False, (False, False, prod)

    def _container_target(self, target, env, live, kind):
        require(
            target in env and type(env[target]) is list and env[target][0] == kind,
            f"Expected {kind}",
        )
        if target in self.state_types:
            self.used_state.add(target)
        elif has_handle(env[target]):
            require(target in live, f"Container {target!r} already consumed")
        return env[target]

    def _bind(self, name, ty, env, live):
        require(name not in env and name not in self.params, f"Duplicate or shadowed name {name!r}")
        env[name] = ty
        if has_handle(ty):
            live.add(name)

    def _block(self, stmts, env, live, facts, ret_ty, loop_live, allow_service, is_loop, ret_facts):
        productive = False
        for idx, stmt in enumerate(stmts):
            kind = stmt[0]
            if kind == "let":
                ty = strip_move(self._expr(stmt[2], env, live, move=True))
                self._bind(stmt[1], ty, env, live)
            elif kind == "set":
                _, reg, expr = stmt
                require(
                    reg in self.state_types and not has_handle(self.state_types[reg]),
                    "Invalid state set",
                )
                self.used_state.add(reg)
                require(type_eq(self._expr(expr, env, live), self.state_types[reg]), "State type mismatch")
            elif kind in ("push_back", "push_front"):
                cty = self._container_target(stmt[1], env, live, "list")
                require(type_eq(self._expr(stmt[2], env, live, move=True), cty[1]), "Element type mismatch")
            elif kind in ("pop_front", "pop_at"):
                cty = self._container_target(stmt[1], env, live, "list")
                if kind == "pop_at":
                    require(self._expr(stmt[2], env, live) == "int", "Index must be int")
                self._bind(stmt[-1], cty[1], env, live)
            elif kind == "map_put":
                cty = self._container_target(stmt[1], env, live, "map")
                require(self._expr(stmt[2], env, live) == cty[1], "Key type mismatch")
                require(type_eq(self._expr(stmt[3], env, live, move=True), cty[2]), "Value mismatch")
            elif kind == "map_take":
                cty = self._container_target(stmt[1], env, live, "map")
                require(self._expr(stmt[2], env, live) == cty[1], "Key type mismatch")
                self._bind(stmt[3], ["option", cty[2]], env, live)
            elif kind == "unpack":
                ty = self._expr(stmt[1], env, live, move=True)
                require(type(ty) is list and ty[0] == "record", "Expected record to unpack")
                require(tuple(k for k, _ in stmt[2]) == tuple(sorted(ty[1])), "Must unpack all fields")
                for field_name, local_name in stmt[2]:
                    self._bind(local_name, ty[1][field_name], env, live)
            elif kind == "if":
                require(self._expr(stmt[1], env, live) == "bool", "Expected bool condition")
                lt, le, ft, fe = set(live), set(live), set(facts), set(facts)
                rt, bt, pt = self._block(
                    stmt[2], dict(env), lt, ft, ret_ty, loop_live, False, False, ret_facts
                )
                re, be, pe = self._block(
                    stmt[3], dict(env), le, fe, ret_ty, loop_live, False, False, ret_facts
                )
                done, res = self._join(
                    (rt, bt, pt, lt, ft), (re, be, pe, le, fe), live, facts, idx, len(stmts)
                )
                productive = productive or res[2]
                if done:
                    return res
            elif kind == "match_option":
                ty = self._expr(stmt[1], env, live, move=True)
                require(type(ty) is list and ty[0] == "option", "Expected option")
                es, ls, fs = dict(env), set(live), set(facts)
                self._bind(stmt[2], ty[1], es, ls)
                ln, fn_facts = set(live), set(facts)
                rs, bs, ps = self._block(
                    stmt[3], es, ls, fs, ret_ty, loop_live, False, False, ret_facts
                )
                rn, bn, pn = self._block(
                    stmt[4], dict(env), ln, fn_facts, ret_ty, loop_live, False, False, ret_facts
                )
                done, res = self._join(
                    (rs, bs, ps, ls, fs), (rn, bn, pn, ln, fn_facts), live, facts, idx, len(stmts)
                )
                productive = productive or res[2]
                if done:
                    return res
            elif kind == "loop":
                require(self._expr(stmt[1], env, live) == "int", "Loop limit must be int")
                if stmt[1].op == "lit":
                    require(0 <= stmt[1].args[0] <= MAX_LOOP_LIMIT, "Loop limit out of bounds")
                require(self._expr(stmt[2], env, live) == "int", "Loop measure must be int")
                if stmt[2].op == "lit":
                    require(stmt[2].args[0] >= 0, "Loop measure cannot be negative")
                _, _, p_b = self._block(
                    stmt[3], dict(env), set(live), set(facts), ret_ty, set(live), False, True, ret_facts
                )
                productive = productive or p_b
            elif kind == "service_loop":
                require(allow_service, "service_loop only permitted at top level of reactive program")
                require(self._expr(stmt[1], env, live) == "int", "max_idle must be int")
                if stmt[1].op == "lit":
                    require(1 <= stmt[1].args[0] <= 64, "max_idle must be in [1, 64]")
                require(
                    any(p.capability and p.capability.effect == "wait" for p in self.basis.primitives.values()),
                    "Reactive service_loop requires a wait capability",
                )
                prev_loop = self.in_service_loop
                self.in_service_loop = True
                try:
                    _, _, p_b = self._block(
                        stmt[2], dict(env), set(live), set(facts), ret_ty, set(live), False, True, ret_facts
                    )
                finally:
                    self.in_service_loop = prev_loop
                require(p_b, "Reactive service_loop has no productive step, commit, or release path")
                self.has_service_loop = True
                productive = True
            elif kind == "break":
                require(loop_live is not None and live == loop_live, "Invalid break or handle leak")
                require(idx == len(stmts) - 1, "Unreachable statement after break")
                return False, True, False
            elif kind == "drain":
                is_reg = stmt[1].op == "var" and stmt[1].args[0] in self.state_types
                ty = self._expr(stmt[1], env, live, move=not is_reg)
                require(type(ty) is list and ty[0] == "list", "drain requires a list")
                ed, ld = dict(env), set(live)
                self._bind(stmt[2], ty[1], ed, ld)
                rd, bd, pd = self._block(
                    stmt[3], ed, ld, set(facts), ret_ty, None, False, False, ret_facts
                )
                require(not rd and not bd and ld == live, "drain body cannot return, break, or leak handles")
                productive = productive or pd
            elif kind == "drop_empty":
                target = stmt[1]
                require(
                    target in env and type(env[target]) is list and env[target][0] in ("list", "map"),
                    "Expected container",
                )
                if target in self.state_types:
                    self.used_state.add(target)
                elif has_handle(env[target]):
                    require(target in live, f"Container {target!r} already consumed")
                    live.remove(target)
            elif kind in ("cap", "call"):
                prod = check_invoke(self, stmt, env, live, facts)
                productive = productive or prod
            elif kind == "return":
                ty = self._expr(stmt[1], env, live, move=True)
                require(type_eq(ty, ret_ty) and not live, "Return type mismatch or unconsumed handles")
                require(idx == len(stmts) - 1, "Unreachable statement after return")
                ret_facts.append(set(facts))
                return True, False, productive
            else:
                raise ValueError(f"Unknown statement {kind!r}")
        if is_loop:
            require(live == loop_live, "Loop body changes outer or leaks local linear handles")
        return False, False, productive

    def verify(self):
        order = function_order(self.spec)
        state_env = {}
        for reg, (ty, init_expr) in self.spec.state.items():
            actual = self._expr(init_expr, {}, set())
            require(type_eq(actual, ty), f"State {reg!r} initializer mismatch")
            if has_handle(ty):
                require(init_expr.op in ("empty_list", "empty_map", "none"), "Linear state must start empty")
            state_env[reg] = ty
        for fname in order:
            fn = self.spec.functions[fname]
            env, live, ret_facts = dict(state_env), set(), []
            for k, ty in fn.inputs.items():
                self._bind(k, ty, env, live)
            returned, broke, prod = self._block(
                fn.body, env, live, set(self.facts), fn.output, None, False, False, ret_facts
            )
            require(returned and not broke, f"Function {fname!r} must return on all paths")
            self.fn_productive[fname] = prod
            self.fn_emits[fname] = set.intersection(*ret_facts) - self.facts if ret_facts else set()
        main_env, main_live, main_ret_facts = dict(state_env), set(), []
        for k, ty in self.spec.inputs.items():
            self._bind(k, ty, main_env, main_live)
        returned, broke, prod = self._block(
            self.spec.body,
            main_env,
            main_live,
            set(self.facts),
            self.spec.output,
            None,
            self.spec.mode == "reactive",
            False,
            main_ret_facts,
        )
        require(returned and not broke, "Program body must return on all paths")
        require(self.spec.mode == "batch" or self.has_service_loop, "Reactive mode needs service_loop")
        require(self.used_children == set(self.children), "Unused sub-construction dependency")
        require(self.used_params == set(self.params), "Unused program parameter")
        require(self.used_state == set(self.state_types), "Unused state register")
        guaranteed = frozenset.intersection(*(frozenset(x) for x in main_ret_facts))
        return ProgramCheck(
            frozenset(self.used_params),
            frozenset(self.used_caps),
            frozenset(self.used_effects),
            frozenset(self.used_children),
            guaranteed,
            self.has_service_loop,
            prod,
        )
