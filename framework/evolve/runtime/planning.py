from ..library.data import require
from ..library.index import Binder


def capabilities(providers, *, private=False):
    require(len(providers) > 0, "Provide at least one callable")
    facts = set()
    if len(providers) > 1:
        facts.add("multiple")
    wire = providers[0].contract.wire_id
    if wire is not None and all(p.contract.wire_id == wire for p in providers):
        facts.add("portable")
    if private and all(p.contract.reusable for p in providers):
        facts.add("reusable")
    if all(p.contract.capacity == 1 for p in providers):
        facts.add("batch.one")
    platforms = {str(p.device).partition(":")[0].lower() for p in providers}
    if len(platforms) == 1 and "mixed" not in platforms:
        kind = platforms.pop()
        if (
            kind.isascii()
            and kind[0:1].isalpha()
            and len(kind) <= 73
            and all(c.isalnum() or c in "._-" for c in kind)
        ):
            facts.add("device." + kind)
    return facts


def default_plan(catalog, *, migrate=False, context=(), reuse=False):
    search = Binder(catalog)
    choices = [
        search.choice("prefix.placement" if reuse else "placement"),
        search.choice("prefill.reuse" if reuse else "prefill.blocks"),
        search.choice("migrate" if migrate else "local"),
        search.choice("generation"),
    ]
    return search.compose(catalog.basis.entry, choices, context=context)
