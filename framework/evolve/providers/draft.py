from dataclasses import replace
from importlib import metadata
from itertools import islice

from ..library.data import require, symbol
from ..runtime.contract import State
from ..vendor.predictors import DISABLED as DISABLED
from ..vendor.predictors import ORDERED, PREDICTORS

Ngram = PREDICTORS[ORDERED].operation


def discover():
    entries = metadata.entry_points(group="evolve.drafters")
    names = [symbol(entry.name) for entry in entries]
    require(len(set(names)) == len(names) and set(names).isdisjoint(PREDICTORS), "Ambiguous drafter name")
    return {**PREDICTORS, **{entry.name: entry for entry in entries}}


def select(name, contract, order=0):
    if not isinstance(name, str):
        require(not order, "Use an n-gram order only with the n-gram predictor")
        return name
    entries = discover()
    require(name in entries, f"No installed drafter named {name!r}")
    entry = entries[name]
    if isinstance(entry, metadata.EntryPoint):
        require(not order, "Use the selected predictor's own controls")
        entry = entry.load()(contract)
    else:
        entry = entry.construct(order)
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
    require(
        type(name) is str and name in PREDICTORS, "External drafter needs a pinned installation identity"
    )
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
