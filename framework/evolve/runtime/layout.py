from ..library import PIPELINE
from ..library.data import fields, integer, require
from ..library.index import Binder
from .planning import capabilities
from .programs import authorize


def member(providers, index):
    from .group import Group

    integer(index, minimum=0, maximum=len(providers) - 1)
    receiver = providers[index]
    require(isinstance(receiver, Group), "Component does not address a group")
    return receiver


def bind(catalog, providers, plan, *, private=False):
    basis = capabilities(providers, private=private)
    local = Binder(catalog).compose(PIPELINE, plan.choices, context=basis).restrict(plan.locks)
    children = []
    for index, proposed in plan.regions:
        worker = member(providers, index)
        original = worker.selection.plan
        if original.snapshot != catalog.id:
            from .installation import refine

            original = refine(
                catalog, original, context=capabilities(worker.members), providers=worker.members
            )
        checked = bind(catalog, worker.members, proposed)
        checked = checked.refinement(original)
        require(checked.id == proposed.id, "Missing worker lock")
        authorize(worker.programs, checked, catalog)
        children.append((index, checked))
    selected = local.nest(children)
    require(selected.id == plan.id, "Unverified serving plan")
    return selected


def recover(search, providers, plan, records, depth=0):
    require(type(records) is list and depth <= 32, "Invalid component records")
    children = []
    for row in records:
        fields(row, ("index", "plan"))
        group = member(providers, row["index"])
        stored = row["plan"]
        require(type(stored) is dict and stored.get("snapshot") == search.catalog.id, "Stale worker choice")
        choices = [search.choice(x["entry"], x["parameters"]) for x in stored["choices"]]
        child = search.compose(PIPELINE, choices, context=capabilities(group.members)).restrict(
            stored["locks"]
        )
        selected = recover(search, group.members, child, stored.get("regions", []), depth + 1)
        from ..library.data import identity

        require(selected.id == identity(stored), "Worker plan differs from verified component")
        children.append((row["index"], selected))
    return plan.nest(children)


async def invoke(provider, index, rows, assignments):
    from .group import Group

    if isinstance(provider, Group):
        selections = tuple(s.regions.get(index, provider.selection) for s in assignments)
        return await provider._step(rows, selections)
    return await provider.step(rows)
