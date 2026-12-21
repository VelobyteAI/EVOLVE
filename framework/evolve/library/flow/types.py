from itertools import count

from ..data import MAX_NUMBER, integer, require, symbol
from ..kernel import valid_type


def strip_move(spec):
    if isinstance(spec, str):
        return spec
    tag = spec[0]
    if tag == "move":
        return strip_move(spec[1])
    if tag in ("option", "list"):
        return [tag, strip_move(spec[1])]
    if tag == "map":
        return ["map", spec[1], strip_move(spec[2])]
    if tag == "record":
        return ["record", {k: strip_move(v) for k, v in spec[1].items()}]
    return spec


def is_move(spec):
    if isinstance(spec, str):
        return False
    tag = spec[0]
    if tag == "move":
        return True
    if tag in ("option", "list"):
        return is_move(spec[1])
    if tag == "map":
        return is_move(spec[2])
    if tag == "record":
        return any(is_move(v) for v in spec[1].values())
    return False


def has_handle(spec):
    if isinstance(spec, str):
        return False
    tag = spec[0]
    if tag == "handle":
        return True
    if tag in ("option", "list", "move"):
        return has_handle(spec[1])
    if tag == "map":
        return has_handle(spec[2])
    return any(has_handle(v) for v in spec[1].values())


def parse_type(spec, *, allow_move=False):
    return valid_type(spec, allow_move=allow_move)


def type_eq(left, right):
    return strip_move(left) == strip_move(right)


class HandleValue:
    __slots__ = ("id", "tag", "payload")

    def __init__(self, hid, tag, payload):
        self.id = hid
        self.tag = tag
        self.payload = payload


def check_value(value, spec, *, live_handles=None, depth=0):
    require(depth <= 24, "Runtime value nested too deeply")
    spec = strip_move(spec)
    if spec == "unit":
        require(value is None, "Expected unit value")
        return value
    if spec == "bool":
        require(type(value) is bool, "Expected bool value")
        return value
    if spec == "int":
        return integer(value, minimum=-MAX_NUMBER, maximum=MAX_NUMBER)
    if spec == "symbol":
        return symbol(value)
    if spec == "bytes":
        require(isinstance(value, (bytes, bytearray)), "Expected bytes value")
        return bytes(value)
    tag = spec[0]
    if tag == "handle":
        require(isinstance(value, HandleValue) and value.tag == spec[1], f"Expected handle[{spec[1]}]")
        if live_handles is not None:
            require(value.id in live_handles, f"Stale or consumed handle[{spec[1]}]")
        return value
    if tag == "option":
        if value is None:
            return None
        return check_value(value, spec[1], live_handles=live_handles, depth=depth + 1)
    if tag == "list":
        require(isinstance(value, (list, tuple)), "Expected list value")
        return [check_value(item, spec[1], live_handles=live_handles, depth=depth + 1) for item in value]
    if tag == "map":
        require(isinstance(value, dict), "Expected map value")
        key_ty, val_ty = spec[1], spec[2]
        return {
            check_value(k, key_ty, live_handles=live_handles, depth=depth + 1): check_value(
                v, val_ty, live_handles=live_handles, depth=depth + 1
            )
            for k, v in value.items()
        }
    if tag == "record":
        require(isinstance(value, dict) and value.keys() == spec[1].keys(), "Record fields mismatch")
        return {
            k: check_value(value[k], fty, live_handles=live_handles, depth=depth + 1)
            for k, fty in spec[1].items()
        }
    raise ValueError(f"Unsupported runtime type {spec!r}")


def collect_handles(value, spec, out):
    spec = strip_move(spec)
    if not has_handle(spec) or value is None:
        return
    tag = spec[0]
    if tag == "handle":
        out.append(value)
        return
    if tag == "option":
        collect_handles(value, spec[1], out)
        return
    if tag == "list":
        for item in value:
            collect_handles(item, spec[1], out)
        return
    if tag == "map":
        for item in value.values():
            collect_handles(item, spec[2], out)
        return
    if tag == "record":
        for k, fty in spec[1].items():
            collect_handles(value[k], fty, out)


class HandleTable:
    def __init__(self, cleanup=None):
        self.live = {}
        self._next_id = count(1)
        self.cleanup = cleanup

    def wrap(self, value, spec):
        spec = strip_move(spec)
        if not has_handle(spec) or value is None:
            return value
        tag = spec[0]
        if tag == "handle":
            hv = HandleValue(next(self._next_id), spec[1], value)
            self.live[hv.id] = hv
            return hv
        if tag == "option":
            return self.wrap(value, spec[1])
        if tag == "list":
            require(isinstance(value, (list, tuple)), "Expected list value")
            return [self.wrap(item, spec[1]) for item in value]
        if tag == "map":
            require(isinstance(value, dict), "Expected map value")
            return {k: self.wrap(v, spec[2]) for k, v in value.items()}
        if tag == "record":
            require(isinstance(value, dict) and value.keys() == spec[1].keys(), "Record fields mismatch")
            return {k: self.wrap(value[k], fty) for k, fty in spec[1].items()}
        return value

    def unwrap(self, value, spec, moved, *, moving=False):
        if is_move(spec) and type(spec) is list and spec[0] == "move":
            moving = True
            spec = spec[1]
        if not has_handle(spec) or value is None:
            return check_value(value, spec)
        tag = spec[0]
        if tag == "handle":
            require(isinstance(value, HandleValue) and value.tag == spec[1], f"Expected handle[{spec[1]}]")
            require(value.id in self.live and value.id not in moved, f"Stale or aliased handle[{spec[1]}]")
            if moving:
                moved.append(value.id)
            return value.payload
        if tag == "option":
            return self.unwrap(value, spec[1], moved, moving=moving)
        if tag == "list":
            require(isinstance(value, list), "Expected list value")
            return [self.unwrap(item, spec[1], moved, moving=moving) for item in value]
        if tag == "map":
            require(isinstance(value, dict), "Expected map value")
            return {
                check_value(k, spec[1]): self.unwrap(v, spec[2], moved, moving=moving)
                for k, v in value.items()
            }
        if tag == "record":
            require(isinstance(value, dict) and value.keys() == spec[1].keys(), "Record fields mismatch")
            return {
                k: self.unwrap(value[k], fty, moved, moving=moving)
                for k, fty in spec[1].items()
            }
        return check_value(value, spec)

    def release_all(self):
        items = list(self.live.values())
        self.live.clear()
        if self.cleanup is not None:
            for hv in items:
                self.cleanup(hv.tag, hv.payload)
