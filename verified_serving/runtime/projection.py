"""Recheck exactly the installed construction closure inside an authenticated release.

Only a trusted installation receipt can select this view. It implements the
read-only binding interface. Search and authoring require the full catalogue.
"""

from dataclasses import dataclass

from ..library import Catalog
from ..library.data import MAX_BYTES, digest, integer, reference, require
from ..library.manifest import dependencies
from ..library.store import header, serialized


def closure(catalog, plan):
    pending = [choice.entry for choice in plan.choices]
    seen = set()
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(dependencies(catalog.get(key)))
    return seen


def freeze(catalog, plan):
    return serialized(catalog, track=closure(catalog, plan))


@dataclass(frozen=True, slots=True)
class Installed:
    id: str
    selection: Catalog

    @property
    def basis(self):
        return self.selection.basis

    @property
    def presets(self):
        return self.selection.presets

    def family(self, key):
        return self.selection.family(key)

    def resolve(self, key, parameters=None):
        return self.selection.resolve(key, parameters)


def activate(payload, snapshot, positions):
    """The caller first checks the payload hash against the supplied installation pin."""
    base = Catalog.empty()
    first = header(snapshot, base.basis.id)
    require(payload.startswith(first), "Unexpected installed release")
    records = []
    for key, (offset, count) in positions.items():
        integer(offset, minimum=len(first), maximum=len(payload) - 1)
        integer(count, minimum=1, maximum=MAX_BYTES)
        end = offset + count
        require(
            end < len(payload) and payload[offset - 1] == payload[end] == 10,
            "Invalid package boundary in installation",
        )
        body = payload[offset:end]
        require(digest(body) == reference(key), "Wrong package at installed offset")
        records.append(body)
    selected = base.extend(records)
    require(selected.objects.keys() == positions.keys(), "Inconsistent activation index")
    return Installed(snapshot, selected)
