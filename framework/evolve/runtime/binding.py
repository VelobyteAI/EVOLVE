from ..architecture.composition import Component
from ..library.data import require


def ports(contract):
    return contract.service_id + ".input", contract.service_id + ".output"


def step(provider):
    source, target = ports(provider.contract)
    component = getattr(provider, "component", None)
    if component is None:
        return Component.leaf(
            source=source, target=target, revision=provider.contract.id, run=provider.step
        )
    require(
        isinstance(component, Component) and (component.source, component.target) == (source, target),
        "Supplied program changes the observable interface",
    )
    return component


def placement(provider, index):
    selected = getattr(provider, "invoke", None) if hasattr(provider, "selection") else None
    if selected is None:
        apply = step(provider)

        def direct(rows, assignments):
            return apply(rows)

        return direct

    def route(rows, assignments):
        selections = tuple(s.regions.get(index, provider.selection) for s in assignments)
        return selected(rows, selections)

    return route
