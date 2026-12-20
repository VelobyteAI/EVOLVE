from collections import defaultdict

from .data import BudgetExceeded, integer, require
from .index import Plan


class Dimension:
    def __init__(self, search, proposals, context, incoming, spend):
        self.source = iter(proposals)
        self.cache = []
        self.keys = set()
        self.finish = False
        self.context = frozenset(context)
        self.incoming = frozenset(incoming)
        self.search = search
        self.spend = spend

    def read(self, index):
        if index < len(self.cache):
            return self.cache[index]
        if self.finish:
            return None
        self.spend()
        try:
            value = next(self.source)
        except StopIteration:
            self.finish = True
            require(self.cache, "Empty component axis")
            return None
        require(isinstance(value, Plan) and not value.regions, "Supply a local plan at each path")
        checked = self.search.compose(
            value.program, value.choices, context=self.context, incoming=self.incoming
        ).restrict(value.locks)
        require(checked.id == value.id, "Component no longer matches its scope")
        if self.cache:
            checked = checked.refinement(self.cache[0])
        key = checked.id
        require(key not in self.keys, "Duplicate component point")
        self.keys.add(key)
        self.cache.append(checked)
        return checked


def combine(search, axes, *, contexts=None, incoming=None, limit=100, budget=10000):
    contexts = contexts or {}
    incoming = incoming or {}
    integer(limit, minimum=0, maximum=1000000)
    integer(budget, minimum=1, maximum=10000000)
    require(0 < len(axes) <= 8192 and () in axes, "Expected a root component")
    require(contexts.keys() <= axes.keys() and incoming.keys() <= axes.keys(), "Foreign component facts")
    children = defaultdict(list)
    for path in axes:
        require(type(path) is tuple and len(path) <= 32, "Invalid component path")
        if path:
            integer(path[-1], minimum=0, maximum=65535)
            require(path[:-1] in axes, "Missing parent component")
            children[path[:-1]].append(path)
    if not limit:
        return

    def spend(n=1):
        nonlocal budget
        if n > budget:
            raise BudgetExceeded("Joint search budget exhausted")
        budget -= n

    paths = sorted(axes)
    dims = [Dimension(search, axes[p], contexts.get(p, ()), incoming.get(p, ()), spend) for p in paths]
    point = [0] * len(paths)
    selected = [d.read(0) for d in dims]
    while limit:
        spend(len(paths))
        result = {}
        for path, local in zip(reversed(paths), reversed(selected), strict=True):
            result[path] = (
                local.nest((p[-1], result[p]) for p in children[path]) if path in children else local
            )
        yield result[()]
        limit -= 1
        if not limit:
            break
        for index in reversed(range(len(paths))):
            candidate = dims[index].read(point[index] + 1)
            if candidate is not None:
                point[index] += 1
                selected[index] = candidate
                break
            point[index] = 0
            selected[index] = dims[index].read(0)
        else:
            return
