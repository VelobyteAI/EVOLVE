from ..data import require
from .syntax import ARITH_OPS, CMP_OPS, LOGIC_OPS
from .types import has_handle, is_move, type_eq


def check_arg(checker, expr, expected, env, live, borrowed):
    if type(expected) is list and expected[0] != "move":
        if expected[0] == "record" and expr.op == "record" and expr.extra == tuple(sorted(expected[1])):
            for k, sub in zip(expr.extra, expr.args, strict=True):
                check_arg(checker, sub, expected[1][k], env, live, borrowed)
            return
        if expected[0] == "list" and expr.op == "list" and type_eq(["list", expr.extra], expected):
            for sub in expr.args:
                check_arg(checker, sub, expected[1], env, live, borrowed)
            return
        if expected[0] == "option" and expr.op == "some":
            check_arg(checker, expr.args[0], expected[1], env, live, borrowed)
            return
    actual = infer_expr(checker, expr, env, live, move=is_move(expected), borrowed=borrowed)
    require(type_eq(actual, expected), "Argument type mismatch")


def infer_expr(checker, node, env, live, *, move, borrowed):
    op = node.op
    if op == "lit":
        val = node.args[0]
        if val is None:
            return "unit"
        if type(val) is bool:
            return "bool"
        if type(val) is int:
            return "int"
        return "symbol"
    if op == "var":
        name = node.args[0]
        if name in env:
            ty = env[name]
            if name in checker.state_types:
                checker.used_state.add(name)
                if has_handle(ty):
                    require(not move, f"Cannot move linear state register {name!r}")
            elif has_handle(ty):
                require(name in live, f"Linear handle {name!r} already consumed")
                if move:
                    require(name not in borrowed, f"Cannot both borrow and move {name!r}")
                    live.remove(name)
                else:
                    borrowed.add(name)
            return ty
        require(name in checker.params, f"Unknown variable or parameter {name!r}")
        checker.used_params.add(name)
        return checker.params[name]
    if op in ARITH_OPS:
        for arg in node.args:
            require(
                infer_expr(checker, arg, env, live, move=False, borrowed=borrowed) == "int",
                "Expected int",
            )
        if op in ("div", "mod") and node.args[1].op == "lit":
            require(node.args[1].args[0] > 0, "Divisor must be positive")
        return "int"
    if op in CMP_OPS:
        a = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        b = infer_expr(checker, node.args[1], env, live, move=False, borrowed=borrowed)
        require(type_eq(a, b) and not has_handle(a), "Invalid comparison operands")
        require(op in ("eq", "ne") or a == "int", "Ordered comparison requires int")
        return "bool"
    if op in LOGIC_OPS or op == "not":
        for arg in node.args:
            require(
                infer_expr(checker, arg, env, live, move=False, borrowed=borrowed) == "bool",
                "Expected bool",
            )
        return "bool"
    if op == "if":
        require(
            infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed) == "bool",
            "Condition must be bool",
        )
        live_a, live_b = set(live), set(live)
        ta = infer_expr(checker, node.args[1], env, live_a, move=move, borrowed=set(borrowed))
        tb = infer_expr(checker, node.args[2], env, live_b, move=move, borrowed=set(borrowed))
        require(type_eq(ta, tb) and live_a == live_b, "Conditional branches disagree on type or handles")
        live.clear()
        live.update(live_a)
        return ta
    if op == "none":
        return ["option", node.extra]
    if op == "some":
        return ["option", infer_expr(checker, node.args[0], env, live, move=move, borrowed=borrowed)]
    if op == "is_some":
        ty = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        require(type(ty) is list and ty[0] == "option", "Expected option")
        return "bool"
    if op == "empty_list":
        return ["list", node.extra]
    if op == "list":
        for item in node.args:
            ty = infer_expr(checker, item, env, live, move=move, borrowed=borrowed)
            require(type_eq(ty, node.extra), "List element type mismatch")
        return ["list", node.extra]
    if op == "len":
        ty = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        require(ty == "bytes" or (type(ty) is list and ty[0] in ("list", "map")), "Expected container")
        return "int"
    if op == "bytes_len":
        require(
            infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed) == "bytes",
            "Expected bytes",
        )
        return "int"
    if op == "at":
        xs = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        idx = infer_expr(checker, node.args[1], env, live, move=False, borrowed=borrowed)
        require(type(xs) is list and xs[0] == "list" and idx == "int", "Invalid list index")
        require(not (move and has_handle(xs[1])), "Use pop_front or pop_at to move linear elements")
        return xs[1]
    if op == "slice":
        xs = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        s = infer_expr(checker, node.args[1], env, live, move=False, borrowed=borrowed)
        e = infer_expr(checker, node.args[2], env, live, move=False, borrowed=borrowed)
        require(s == "int" and e == "int", "Slice bounds must be int")
        require(
            xs == "bytes" or (type(xs) is list and xs[0] == "list" and not has_handle(xs[1])),
            "Slice requires bytes or non-linear list",
        )
        return xs
    if op == "record":
        items = {
            k: infer_expr(checker, v, env, live, move=move, borrowed=borrowed)
            for k, v in zip(node.extra, node.args, strict=True)
        }
        return ["record", items]
    if op == "field":
        rec = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        require(type(rec) is list and rec[0] == "record" and node.extra in rec[1], "Unknown record field")
        fty = rec[1][node.extra]
        require(not (move and has_handle(fty)), "Use unpack to move linear record fields")
        return fty
    if op == "with":
        rec = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        require(
            type(rec) is list and rec[0] == "record" and not has_handle(rec),
            "Cannot update linear record",
        )
        updated = dict(rec[1])
        for k, v in zip(node.extra, node.args[1:], strict=True):
            require(k in updated, f"Unknown record field {k!r}")
            ty = infer_expr(checker, v, env, live, move=False, borrowed=borrowed)
            require(type_eq(ty, updated[k]), "Field update type mismatch")
        return ["record", updated]
    if op == "empty_map":
        return ["map", node.extra[0], node.extra[1]]
    if op == "map_has":
        m = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        k = infer_expr(checker, node.args[1], env, live, move=False, borrowed=borrowed)
        require(type(m) is list and m[0] == "map" and m[1] == k, "Invalid map_has")
        return "bool"
    if op == "map_get":
        m = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        k = infer_expr(checker, node.args[1], env, live, move=False, borrowed=borrowed)
        require(type(m) is list and m[0] == "map" and m[1] == k, "Invalid map_get")
        require(not (move and has_handle(m[2])), "Use map_take to move linear map entries")
        return m[2]
    if op == "map_keys":
        m = infer_expr(checker, node.args[0], env, live, move=False, borrowed=borrowed)
        require(type(m) is list and m[0] == "map", "Expected map")
        return ["list", m[1]]
    raise ValueError(f"Unsupported expression {op!r}")
