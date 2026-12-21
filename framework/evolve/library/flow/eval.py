from ..data import MAX_NUMBER, integer, require
from .syntax import ARITH_OPS, CMP_OPS
from .types import HandleValue, is_move

MOVED = object()


def _arith(op, a, b):
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "mul":
        return a * b
    if op == "div":
        require(b != 0, "Zero divisor")
        return a // b
    if op == "mod":
        require(b != 0, "Zero modulus")
        return a % b
    return min(a, b) if op == "min" else max(a, b)


def _cmp(op, a, b):
    if op == "eq":
        return a == b
    if op == "ne":
        return a != b
    return a < b if op == "lt" else a <= b


def eval_expr(node, frame, state, params):
    op = node.op
    if op == "lit":
        return node.args[0]
    if op == "var":
        name = node.args[0]
        if name in frame:
            val = frame[name]
            require(val is not MOVED, f"Use of moved linear variable {name!r}")
            return val
        if name in state:
            return state[name]
        return params[name]
    if op in ARITH_OPS:
        a = integer(eval_expr(node.args[0], frame, state, params))
        b = integer(eval_expr(node.args[1], frame, state, params))
        return integer(_arith(op, a, b), minimum=-MAX_NUMBER, maximum=MAX_NUMBER)
    if op in CMP_OPS:
        return _cmp(
            op,
            eval_expr(node.args[0], frame, state, params),
            eval_expr(node.args[1], frame, state, params),
        )
    if op == "and":
        return all(eval_expr(a, frame, state, params) for a in node.args)
    if op == "or":
        return any(eval_expr(a, frame, state, params) for a in node.args)
    if op == "not":
        return not eval_expr(node.args[0], frame, state, params)
    if op == "if":
        branch = node.args[1] if eval_expr(node.args[0], frame, state, params) else node.args[2]
        return eval_expr(branch, frame, state, params)
    if op == "none":
        return None
    if op == "some":
        return eval_expr(node.args[0], frame, state, params)
    if op == "is_some":
        return eval_expr(node.args[0], frame, state, params) is not None
    if op == "empty_list":
        return []
    if op == "list":
        return [eval_expr(a, frame, state, params) for a in node.args]
    if op == "len" or op == "bytes_len":
        return len(eval_expr(node.args[0], frame, state, params))
    if op == "at":
        xs = eval_expr(node.args[0], frame, state, params)
        idx = integer(eval_expr(node.args[1], frame, state, params), minimum=0)
        require(idx < len(xs), "List index out of bounds")
        return xs[idx]
    if op == "slice":
        xs = eval_expr(node.args[0], frame, state, params)
        s = integer(eval_expr(node.args[1], frame, state, params), minimum=0)
        e = integer(eval_expr(node.args[2], frame, state, params), minimum=s, maximum=len(xs))
        return xs[s:e]
    if op == "record":
        return {
            k: eval_expr(v, frame, state, params)
            for k, v in zip(node.extra, node.args, strict=True)
        }
    if op == "field":
        return eval_expr(node.args[0], frame, state, params)[node.extra]
    if op == "with":
        base = dict(eval_expr(node.args[0], frame, state, params))
        for k, v in zip(node.extra, node.args[1:], strict=True):
            base[k] = eval_expr(v, frame, state, params)
        return base
    if op == "empty_map":
        return {}
    if op == "map_has":
        return eval_expr(node.args[1], frame, state, params) in eval_expr(
            node.args[0], frame, state, params
        )
    if op == "map_get":
        m = eval_expr(node.args[0], frame, state, params)
        k = eval_expr(node.args[1], frame, state, params)
        require(k in m, f"Missing map key {k!r}")
        return m[k]
    if op == "map_keys":
        return list(eval_expr(node.args[0], frame, state, params).keys())
    raise ValueError(f"Unknown expression op {op!r}")


def has_handle_val(val):
    if isinstance(val, HandleValue):
        return True
    if isinstance(val, list):
        return any(has_handle_val(x) for x in val)
    if isinstance(val, dict):
        return any(has_handle_val(v) for v in val.values())
    return False


def consume_vars(node, frame, ty=None, *, moving=False):
    if ty is not None:
        if type(ty) is list and ty[0] == "move":
            moving = True
            ty = ty[1]
        elif not moving and not is_move(ty):
            return
    op = node.op
    if op == "var" and node.args[0] in frame:
        if moving or (ty is not None and is_move(ty)) or (ty is None and has_handle_val(frame[node.args[0]])):
            frame[node.args[0]] = MOVED
    elif op in ("some", "list"):
        elem_ty = ty[1] if ty and type(ty) is list and ty[0] in ("option", "list") else None
        for arg in node.args:
            consume_vars(arg, frame, elem_ty, moving=moving)
    elif op == "record":
        fields_ty = ty[1] if ty and type(ty) is list and ty[0] == "record" else None
        for k, arg in zip(node.extra, node.args, strict=True):
            consume_vars(arg, frame, fields_ty[k] if fields_ty else None, moving=moving)
    elif op == "if":
        for arg in node.args[1:]:
            consume_vars(arg, frame, ty, moving=moving)
