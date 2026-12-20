from collections.abc import Callable
from dataclasses import dataclass

from ...architecture.discovery import members


@dataclass(frozen=True, slots=True)
class Predictor:
    operation: Callable
    disabled: bool = False
    order: int = 0

    def construct(self, order):
        if self.order:
            return self.operation(order or self.order)
        if order:
            raise ValueError("This predictor has no order")
        return self.operation


PREDICTORS = members(__file__, __package__, "*.py", "predictor")
(DISABLED,) = (name for name, entry in PREDICTORS.items() if entry.disabled)
(ORDERED,) = (name for name, entry in PREDICTORS.items() if entry.order)
PLAIN = tuple(name for name, entry in PREDICTORS.items() if not entry.disabled and not entry.order)
