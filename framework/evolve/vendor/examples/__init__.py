from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType

from ...architecture.discovery import members


@dataclass(frozen=True, slots=True)
class Example:
    bind: Callable
    load: Callable | None = None
    default: bool = False
    default_tensor: bool = False
    cpu_only: bool = False
    cache: bool = False
    capacity: int = 8
    context: int = 128


_EXAMPLES = members(__file__, __package__, "*.py", "program")
EXAMPLES = MappingProxyType({name.replace("_", "-"): entry for name, entry in _EXAMPLES.items()})
(DEFAULT,) = (name for name, entry in EXAMPLES.items() if entry.default)
(TENSOR,) = (name for name, entry in EXAMPLES.items() if entry.default_tensor)
