import inspect

from ..data import Invalid, integer, require
from ..domain import translate
from .check import MAX_LOOP_LIMIT
from .eval import MOVED, consume_vars, eval_expr, has_handle_val
from .types import HandleTable, check_value, collect_handles, has_handle

MAX_EXEC_STEPS = 200_000
MAX_CONTAINER = 65536


class ProgramError(Invalid):
    pass


class _Signal(Exception):
    pass


class _Break(_Signal):
    pass


class _Return(_Signal):
    def __init__(self, value):
        self.value = value


class Machine:
    def __init__(self, family, point=None, *, basis=None):
        self.program = family.program
        require(self.program is not None, "Expected a construction program")
        self.controls = dict(family.domain.bind(point))
        self.family = family
        self.basis = basis

    def _eval(self, node, frame, state, params):
        return eval_expr(node, frame, state, params)

    def _eval_move(self, node, frame, state, params, ty=None):
        value = eval_expr(node, frame, state, params)
        consume_vars(node, frame, ty)
        return value

    def _init_state(self, program, params):
        return {
            reg: eval_expr(init_expr, {}, {}, params)
            for reg, (_, init_expr) in program.spec.state.items()
        }

    def _eval_args(self, args, inputs, frame, state, params):
        return {
            k: self._eval_move(
                v, frame, state, params, ["move", inputs[k]] if has_handle(inputs[k]) else inputs[k]
            )
            for k, v in args.items()
        }

    async def _run_block(self, stmts, prog, frame, state, params, cap_invoke, children, progress, budget):
        for stmt in stmts:
            budget[0] -= 1
            require(budget[0] >= 0, "Program execution step budget exceeded")
            kind = stmt[0]
            if kind == "let":
                frame[stmt[1]] = self._eval_move(stmt[2], frame, state, params)
            elif kind == "set":
                state[stmt[1]] = eval_expr(stmt[2], frame, state, params)
            elif kind == "push_back":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                require(len(target) < MAX_CONTAINER, "Container capacity exceeded")
                target.append(self._eval_move(stmt[2], frame, state, params))
            elif kind == "push_front":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                require(len(target) < MAX_CONTAINER, "Container capacity exceeded")
                target.insert(0, self._eval_move(stmt[2], frame, state, params))
            elif kind == "pop_front":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                require(len(target) > 0, f"Cannot pop from empty list {stmt[1]!r}")
                frame[stmt[2]] = target.pop(0)
            elif kind == "pop_at":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                idx = integer(eval_expr(stmt[2], frame, state, params), minimum=0)
                require(idx < len(target), f"pop_at index {idx} out of bounds")
                frame[stmt[3]] = target.pop(idx)
            elif kind == "map_put":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                key = eval_expr(stmt[2], frame, state, params)
                val = self._eval_move(stmt[3], frame, state, params)
                if key in target and (has_handle_val(val) or has_handle_val(target[key])):
                    raise ProgramError("Cannot overwrite live linear map entry")
                require(key in target or len(target) < MAX_CONTAINER, "Container capacity exceeded")
                target[key] = val
            elif kind == "map_take":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                key = eval_expr(stmt[2], frame, state, params)
                frame[stmt[3]] = target.pop(key, None)
            elif kind == "unpack":
                rec = self._eval_move(stmt[1], frame, state, params)
                for field_name, local_name in stmt[2]:
                    frame[local_name] = rec[field_name]
            elif kind == "if":
                branch = stmt[2] if eval_expr(stmt[1], frame, state, params) else stmt[3]
                await self._run_block(branch, prog, frame, state, params, cap_invoke, children, progress, budget)
            elif kind == "match_option":
                val = self._eval_move(stmt[1], frame, state, params)
                branch = stmt[3] if val is not None else stmt[4]
                if val is not None:
                    frame[stmt[2]] = val
                await self._run_block(branch, prog, frame, state, params, cap_invoke, children, progress, budget)
            elif kind == "loop":
                limit = integer(eval_expr(stmt[1], frame, state, params), minimum=0, maximum=MAX_LOOP_LIMIT)
                for _ in range(limit):
                    before = integer(eval_expr(stmt[2], frame, state, params), minimum=0)
                    try:
                        await self._run_block(
                            stmt[3], prog, dict(frame), state, params, cap_invoke, children, progress, budget
                        )
                    except _Break:
                        break
                    after = integer(eval_expr(stmt[2], frame, state, params), minimum=0)
                    require(after < before, "Loop measure failed to decrease")
            elif kind == "service_loop":
                max_idle = integer(eval_expr(stmt[1], frame, state, params), minimum=1, maximum=64)
                idle = 0
                while True:
                    mark = [False]
                    try:
                        await self._run_block(
                            stmt[2], prog, dict(frame), state, params, cap_invoke, children, mark, [MAX_EXEC_STEPS]
                        )
                    except _Break:
                        break
                    if mark[0]:
                        idle = 0
                    else:
                        idle += 1
                        require(idle <= max_idle, "Non-productive service loop")
            elif kind == "break":
                raise _Break()
            elif kind == "drain":
                if stmt[1].op == "var" and stmt[1].args[0] in state:
                    items = list(state[stmt[1].args[0]])
                    state[stmt[1].args[0]] = []
                else:
                    items = self._eval_move(stmt[1], frame, state, params)
                require(len(items) <= MAX_LOOP_LIMIT, "Drain list exceeds loop limit")
                for elem in items:
                    sub = dict(frame)
                    sub[stmt[2]] = elem
                    await self._run_block(
                        stmt[3], prog, sub, state, params, cap_invoke, children, progress, budget
                    )
            elif kind == "drop_empty":
                target = frame[stmt[1]] if stmt[1] in frame else state[stmt[1]]
                require(len(target) == 0, f"Cannot drop non-empty container {stmt[1]!r}")
                if stmt[1] in frame:
                    frame[stmt[1]] = MOVED
            elif kind == "cap":
                _, cap_name, args, out = stmt
                val, effect = await cap_invoke(
                    cap_name,
                    {k: eval_expr(v, frame, state, params) for k, v in args.items()},
                    lambda k, expr, ty: consume_vars(expr, frame, ty),
                    args,
                )
                if effect in ("step", "commit", "release"):
                    progress[0] = True
                if out is not None:
                    frame[out] = val
            elif kind == "call":
                _, target, args, out = stmt
                if target in prog.spec.functions:
                    fn = prog.spec.functions[target]
                    sub_frame = self._eval_args(args, fn.inputs, frame, state, params)
                    result = await self._exec_fn(
                        fn, sub_frame, prog, state, params, cap_invoke, children, progress, budget
                    )
                else:
                    child = prog.children[target]
                    sub_inputs = self._eval_args(args, child.program.inputs, frame, state, params)
                    result, child_progressed = await children[target](
                        sub_inputs, translate(child.bindings, params)
                    )
                    progress[0] = progress[0] or child_progressed
                if out is not None:
                    frame[out] = result
            elif kind == "return":
                raise _Return(self._eval_move(stmt[1], frame, state, params))

    async def _exec_fn(self, fn, sub_frame, prog, state, params, cap_invoke, children, progress, budget):
        try:
            await self._run_block(
                fn.body, prog, sub_frame, state, params, cap_invoke, children, progress, budget
            )
        except _Return as ret:
            return ret.value
        raise ProgramError(f"Function {fn.name!r} ended without return")

    async def run(self, inputs, basis=None, handlers=None, *, guard=None):
        basis = basis or self.basis
        require(basis is not None, "Missing capability basis")
        handlers = handlers or {}
        table = HandleTable() if guard is None else None
        live_set = table.live if table is not None else None

        async def default_guard(cap_name, cap, arg_values, handler):
            moved = []
            raw_args = {k: table.unwrap(arg_values[k], ty, moved) for k, ty in cap.inputs}
            try:
                res = handler(**raw_args)
                out = await res if inspect.isawaitable(res) else res
            finally:
                for hid in moved:
                    table.live.pop(hid, None)
            return check_value(table.wrap(out, cap.output), cap.output, live_handles=table.live)

        active_guard = guard or default_guard

        async def invoke(program, raw_inputs, params):
            state = self._init_state(program, params)
            frame = check_value(raw_inputs, ["record", dict(program.inputs)], live_handles=live_set)
            child_runners = {
                alias: (lambda sub_in, sub_p, ch=child.program: invoke(ch, sub_in, sub_p))
                for alias, child in program.children.items()
            }

            async def cap_invoke(cap_name, arg_values, consume_cb, raw_args):
                prim = basis.primitive(cap_name)
                cap = prim.capability
                require(cap_name in handlers, f"Missing capability handler for {cap_name!r}")
                for arg_name, arg_ty in cap.inputs:
                    consume_cb(arg_name, raw_args[arg_name], arg_ty)
                res = active_guard(cap_name, cap, arg_values, handlers[cap_name])
                val = await res if inspect.isawaitable(res) else res
                return val, cap.effect

            progress = [False]
            try:
                await self._run_block(
                    program.spec.body,
                    program,
                    frame,
                    state,
                    params,
                    cap_invoke,
                    child_runners,
                    progress,
                    [MAX_EXEC_STEPS],
                )
            except _Return as ret:
                require(
                    not any(has_handle_val(v) for v in state.values()),
                    "Program exited with unconsumed state handles",
                )
                return check_value(ret.value, program.output, live_handles=live_set), progress[0]
            raise ProgramError("Program terminated without return")

        if table is None:
            result, _ = await invoke(self.program, inputs, self.controls)
            return result
        wrapped_in = table.wrap(inputs, ["record", dict(self.program.inputs)])
        result, _ = await invoke(self.program, wrapped_in, self.controls)
        returned = []
        collect_handles(result, self.program.output, returned)
        returned_ids = {hv.id for hv in returned}
        require(all(hid in returned_ids for hid in table.live), "Program leaked linear handles")
        out_raw = table.unwrap(result, self.program.output, [])
        for hid in returned_ids:
            table.live.pop(hid, None)
        return out_raw
