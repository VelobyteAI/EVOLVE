from dataclasses import dataclass

from . import Predictor


@dataclass(frozen=True, slots=True)
class Ngram:
    order: int = 3

    def __post_init__(self):
        if type(self.order) is not int or not 1 <= self.order <= 32:
            raise ValueError("Expected order in 1 to 32")

    def extend(self, memory, tokens, start, width):
        slots = [0] * 256 if memory is None else list(memory)
        for i in range(max(self.order, start), len(tokens)):
            slots[hash(tokens[i - self.order : i]) % len(slots)] = i
        hints = ()
        if len(tokens) > self.order:
            key = tokens[-self.order :]
            i = slots[hash(key) % len(slots)]
            if i and tokens[i - self.order : i] == key:
                hints = tokens[i : i + width]
        return tuple(slots), hints

    def installation(self):
        return dict(name="ngram.v1", order=self.order)


predictor = Predictor(Ngram, order=3)
