"""The serialization boundary for untrusted, declarative library data."""

import hashlib
import json
import re
from types import MappingProxyType

MAX_BYTES = 64 * 1024
MAX_NUMBER = (1 << 53) - 1
SYMBOL = re.compile(r"[a-z][a-z0-9_.-]{0,79}\Z")
IDENTITY = re.compile(r"sha256:[0-9a-f]{64}\Z")


class Invalid(ValueError):
    """A contract, declaration or supplied binding was invalid."""


class BudgetExceeded(Invalid):
    """Completion is unknown because a configured budget was reached."""


class Conflict(Invalid):
    """The caller must start from the currently published snapshot."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def symbol(value):
    require(isinstance(value, str) and SYMBOL.fullmatch(value), f"Invalid name {value!r}")
    return value


def reference(value):
    require(isinstance(value, str) and IDENTITY.fullmatch(value), "Expected an immutable sha256 reference")
    return value


def integer(value, *, minimum=-MAX_NUMBER, maximum=MAX_NUMBER):
    require(
        type(value) is int and minimum <= value <= maximum, f"Expected integer in [{minimum}, {maximum}]"
    )
    return value


def fields(obj, required, optional=()):
    require(type(obj) is dict, "Expected an object")
    missing = set(required) - obj.keys()
    unknown = obj.keys() - set(required) - set(optional)
    require(not missing and not unknown, f"Missing {sorted(missing)}, unknown {sorted(unknown)}")
    return obj


def names(xs, limit=32, unique=True):
    require(type(xs) is list and len(xs) <= limit, f"Expected up to {limit} names")
    result = tuple(map(symbol, xs))
    require(not unique or len(result) == len(set(result)), "Duplicate name")
    return result


def canonical(value):
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode("ascii")


def digest(blob):
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def identity(value):
    return digest(canonical(value))


def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, f"Duplicate key {key!r}")
        result[key] = value
    return result


def _reject(value):
    raise Invalid(f"Expected an exact integer, got {value!r}")


def _validate(value, depth=0):
    require(depth <= 20, "Data nested too deeply")
    if isinstance(value, dict):
        for key, item in value.items():
            require(len(key) <= 100 and key.isascii(), "Invalid object key")
            _validate(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _validate(item, depth + 1)
    elif isinstance(value, str):
        require(len(value) <= 256 and value.isascii(), "Invalid string")
    elif type(value) is not bool:
        integer(value)


def parse(raw):
    require(isinstance(raw, (bytes, str)) and 0 < len(raw) <= MAX_BYTES, "Invalid package size")
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        result = json.loads(text, object_pairs_hook=_pairs, parse_float=_reject, parse_constant=_reject)
        _validate(result)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Invalid(str(exc)) from exc
    require(type(result) is dict and len(canonical(result)) <= MAX_BYTES, "Expected a bounded object")
    return result


def frozen(mapping):
    return MappingProxyType(dict(mapping))
