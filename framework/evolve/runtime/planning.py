from ..library import PIPELINE
from ..library.data import require
from ..library.index import Binder


def capabilities(providers, *, private=False):
    require(len(providers) > 0, "Provide at least one callable")
    facts = set()
    if len(providers) > 1:
        facts.add("fleet")
    wire = providers[0].contract.wire_id
    if wire is not None and all(p.contract.wire_id == wire for p in providers):
        facts.add("portable")
    if private and all(p.contract.reusable for p in providers):
        facts.add("reusable")
    if all(p.contract.capacity == 1 for p in providers):
        facts.add("batch.one")
    for kind in ("cpu", "cuda"):
        if all(p.device.split(":")[0] == kind for p in providers):
            facts.add(kind)
    return facts


def default_plan(catalog, *, migrate=False, context=(), reuse=False):
    search = Binder(catalog)
    choices = [
        search.choice("prefix.placement" if reuse else "placement"),
        search.choice("prefill.reuse" if reuse else "prefill.blocks"),
        search.choice("migrate" if migrate else "local"),
        search.choice("generation"),
    ]
    return search.compose(PIPELINE, choices, context=context)
