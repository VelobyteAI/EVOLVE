from collections import defaultdict

from .data import require
from .index import Binder, Search


def extend(search, catalog, added):
    before = search.catalog
    require(
        before.basis.id == catalog.basis.id and before.objects.keys() <= catalog.objects.keys(),
        "Invalid index update",
    )
    require(set(added) == catalog.objects.keys() - before.objects.keys(), "Incomplete match update")
    if search.native is not None:
        return Search(catalog, native=search.factory)
    fresh = object.__new__(Search)
    Binder.__init__(fresh, catalog)
    fresh.native = None
    fresh.factory = None
    fresh.adjacent = search.adjacent.copy()
    fresh.postings = search.postings.copy()
    fresh.scopes = search.scopes.copy()
    fresh.lengths = search.lengths.copy()
    links = defaultdict(list)
    inserts = defaultdict(set)
    dirty = set()
    for key in added:
        if key in catalog.relations:
            edge = catalog.relations[key]
            links[edge.left].append(edge)
            links[edge.right].append(edge)
            if edge.kind == "specialize":
                dirty.add(catalog.family(edge.left).pattern)
        else:
            pattern = catalog.family(key).pattern
            dirty.add(pattern)
            inserts[pattern].add(key)
    for node, edges in links.items():
        fresh.adjacent[node] = sorted([*search.adjacent.get(node, ()), *edges], key=lambda e: e.id)
    for pattern in dirty:
        rows = search.postings.get(pattern, ())
        keys = tuple(sorted(key for key in (*rows, *inserts[pattern]) if key not in catalog.presets))
        if not keys:
            fresh.postings.pop(pattern, None)
            fresh.scopes.pop(pattern, None)
            continue
        fresh.postings[pattern] = keys
        groups = defaultdict(list)
        for key in keys:
            groups[catalog.family(key).needs].append(key)
        fresh.scopes[pattern] = tuple((needs, tuple(group)) for needs, group in groups.items())
    heads = {p[0] for p in dirty}
    lengths = defaultdict(set)
    for pattern in fresh.postings:
        if pattern[0] in heads:
            lengths[pattern[0]].add(len(pattern))
    for name in heads:
        if name in lengths:
            fresh.lengths[name] = tuple(sorted(lengths[name]))
        else:
            fresh.lengths.pop(name, None)
    return fresh


class Reader:
    def __init__(self, store, *, snapshot=None, native=None):
        self.store = store
        self.search = store.load(snapshot).search(native=native)

    def refresh(self, *, expected=None):
        current = self.search.catalog
        updated, delta = self.store._read(current, expected)
        if not delta:
            return self.search
        self.search = extend(self.search, updated, delta)
        return self.search
