"""An explicitly bounded grid over any registered parameter domain."""

from itertools import product
from math import prod

from .data import BudgetExceeded, integer, require


def choices(search, initial, grid, *, limit=16, locks=()):
    """Preserve omitted values and include the initial selection exactly once.

    Resolve every candidate before calling any executable. An invalid value,
    unknown control or exhausted budget fails the whole grid. Joint conditions
    and locked arguments filter out inapplicable combinations.
    """
    integer(limit, minimum=1, maximum=256)
    require(initial.snapshot == search.catalog.id, "Stale initial choice")
    require(type(grid) is dict and grid, "Specify a nonempty grid of parameter lists")
    domain = search.refine(initial.entry, initial.parameters, locks=locks)
    base = domain.bind()
    for key, xs in grid.items():
        require(type(xs) is list and 1 <= len(xs) <= 256, "Expected a bounded nonempty list of values")
        for value in xs:
            domain.partial({key: value})
        require(len(set(xs)) == len(xs), f"Repeated value for {key}")
    require(prod(map(len, grid.values())) <= 65536, "Grid exceeds the combination budget")
    keys = sorted(grid)
    result = [search.choice(initial.entry, base)]
    for values in product(*(grid[key] for key in keys)):
        point = {**base, **dict(zip(keys, values, strict=True))}
        if point == base or not all(test.value(point) for test in domain.conditions):
            continue
        if len(result) >= limit:
            raise BudgetExceeded("Grid exceeds the number of requested bindings")
        result.append(search.choice(initial.entry, point))
    return tuple(result)
