"""Check uniqueness across all outstanding requests, including unrelated batches."""

import asyncio

from ..library.data import require
from .contract import Outcome


class Ownership:
    def __init__(self, provider, on_fault=None):
        self.provider = provider
        self.held = set()
        self.on_fault = on_fault
        self.quarantined = []

    def _dispose(self, state):
        try:
            self.provider.release(state)
        except (Exception, asyncio.CancelledError) as error:
            # The provider may have released the allocation before raising.
            # Keep its handle for diagnosis. A retry risks a double release.
            self.quarantined.append(state)
            if self.on_fault is None:
                raise
            self.on_fault(error)

    def acquire(self, state):
        require(state is not None and id(state) not in self.held, "Aliased or missing restored state")
        require(all(state is not x for x in self.quarantined), "Reused a quarantined handle")
        self.held.add(id(state))
        return state

    def release(self, state):
        if state is not None:
            self.held.remove(id(state))
            self._dispose(state)

    def accept(self, rows, results):
        new = set()
        try:
            require(type(results) is tuple and len(results) == len(rows), "Wrong row count")
            deltas = []
            for result, row in zip(results, rows, strict=True):
                require(isinstance(result, Outcome), "Malformed step result")
                handle = id(result.state)
                require(handle not in self.held and handle not in new, "Aliased row state")
                new.add(handle)
                deltas.append(result.check(self.provider.contract, row))
        except BaseException:
            # An invalid result may itself be another request's live handle.
            # Release only fresh results, once, before reporting failure.
            discarded = set()
            if isinstance(results, (tuple, list)):
                for result in results:
                    if isinstance(result, Outcome) and result.state is not None:
                        key = id(result.state)
                        if key not in self.held and key not in discarded:
                            self._dispose(result.state)
                            discarded.add(key)
            raise
        self.held.update(new)
        return deltas
