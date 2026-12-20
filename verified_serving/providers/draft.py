"""Optional predictors used only during step construction inside the provider."""

from dataclasses import dataclass, replace
from importlib import metadata
from itertools import islice

from ..library.data import integer, require
from ..runtime.contract import State


def suffix(tokens, width):
    for k in range(min(12, len(tokens) - 1), 0, -1):
        suffix = tokens[-k:]
        for i in range(len(tokens) - k - 1, -1, -1):
            if tokens[i : i + k] == suffix:
                return tokens[i + k : i + k + width]
    return ()


def repeat(tokens, width):
    return (tokens[-1],) * width


def none(tokens, width):
    return ()


@dataclass(frozen=True, slots=True)
class Ngram:
    """An immutable per-request index over just the committed prefix.

    Each slot remembers one end position. Check the exact tokens after
    looking up a slot. A collision costs an opportunity, never a commitment.
    """

    order: int = 3

    def __post_init__(self):
        integer(self.order, minimum=1, maximum=32)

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


_BUILTINS = {"none": none, "repeat": repeat, "suffix": suffix, "ngram": Ngram}


def discover():
    """Read metadata only. Import a third-party factory only after explicit selection."""
    entries = metadata.entry_points(group="verified_serving.drafters")
    names = [entry.name for entry in entries]
    require(len(set(names)) == len(names) and set(names).isdisjoint(_BUILTINS), "Ambiguous drafter name")
    return {**_BUILTINS, **{entry.name: entry for entry in entries}}


def select(name, contract, order=0):
    if not isinstance(name, str):
        require(not order, "Use an n-gram order only with the n-gram predictor")
        return name
    entries = discover()
    require(name in entries, f"No installed drafter named {name!r}")
    entry = entries[name]
    if entry is Ngram:
        return Ngram(order or 3)
    require(not order, "Use an n-gram order only with the n-gram predictor")
    if isinstance(entry, metadata.EntryPoint):
        entry = entry.load()(contract)
    require(callable(entry) or callable(getattr(entry, "extend", None)), "Expected a predictor")
    return entry


def declare(spec, proposer):
    if hasattr(proposer, "extend"):
        state = State("prediction-state", "private", transfer="reconstruct")
        return replace(spec, states=(*spec.states, state))
    return spec


def installation(name, proposer):
    if hasattr(proposer, "installation"):
        return proposer.installation()
    require(name in ("none", "repeat", "suffix"), "External drafter needs a pinned installation identity")
    return name


def predict(proposer, tokens, width, contract, previous=None):
    memory = None
    if not width:
        return (), memory
    if hasattr(proposer, "extend"):
        prior = None if previous is None else previous.auxiliary
        start = len(previous.tokens) if prior is not None else 0
        memory, proposed = proposer.extend(prior, tokens, start, width)
    else:
        proposed = proposer(tokens, width)
    offered = tuple(islice(proposed, width + 1))
    require(len(offered) <= width, "Draft exceeds budget")
    contract.tokens(offered)
    return offered, memory
