"""Optional exact, opaque prompt snapshots within one explicitly private fleet."""

import asyncio
import struct
from collections import Counter, OrderedDict
from dataclasses import dataclass

from ..library.data import require
from .contract import Invocation, Outcome


@dataclass(frozen=True, slots=True)
class Saved:
    owner: int
    length: int
    payload: bytes
    cost: int


def _key(tokens):
    return struct.pack(f"<{len(tokens)}I", *tokens)


class Prefix:
    """Limit both serialized storage and the number of Python metadata records.

    A provider explicitly warrants that restore on a fresh request is equivalent
    to a new prefill for this model version. No layout or draft knowledge enters
    this directory. Never share it across independently authorized tenants.
    """

    def __init__(self, fleet, controls):
        self.fleet = fleet
        self.capacity = controls["kib"] * 1024
        self.minimum = controls["minimum"]
        self.limit = controls["entries"]
        self.clear()

    def clear(self):
        self.saved = OrderedDict()
        self.lengths = Counter()
        self.used = 0

    def find(self, prompt):
        if not self.saved or len(prompt) < self.minimum:
            return None
        encoded = _key(prompt[: max(self.lengths)])
        for length in sorted(self.lengths, reverse=True):
            if length > len(prompt):
                continue
            key = encoded[: length * 4]
            hit = self.saved.get(key)
            if hit is not None and self.fleet.instances[hit.owner].available:
                self.saved.move_to_end(key)
                return hit
        return None

    def _insert(self, key, entry):
        if key in self.saved:
            self.used -= self.saved.pop(key).cost
            self.lengths[entry.length] -= 1
        while self.used + entry.cost > self.capacity or len(self.saved) >= self.limit:
            _, removed = self.saved.popitem(last=False)
            self.used -= removed.cost
            self.lengths[removed.length] -= 1
            if not self.lengths[removed.length]:
                del self.lengths[removed.length]
            self.fleet.metrics["prefix_evictions"] += 1
        self.saved[key] = entry
        self.used += entry.cost
        self.lengths[entry.length] += 1
        self.fleet.metrics["prefix_saved"] += 1

    def save(self, worker, item):
        length = len(item.prompt)
        if length < self.minimum or 4 * length >= self.capacity:
            self._resume(worker, item)
            return
        ticket = item.borrow()
        self.fleet.spawn(self._save(worker, item, ticket))

    async def _save(self, worker, item, ticket):
        try:
            async with worker.access:
                require(item.current(ticket), "Cancelled before saving prompt")
                payload = await worker.provider.export(item.state)
            require(
                type(payload) is bytes and 0 < len(payload) <= worker.provider.contract.max_transfer_bytes,
                "Invalid prompt snapshot",
            )
            require(item.current(ticket), "Cancelled during prompt export")
            cost = 4 * ticket.offset + len(payload)
            if cost <= self.capacity:
                self._insert(_key(item.prompt), Saved(worker.index, ticket.offset, payload, cost))
            item.outstanding = None
        except (Exception, asyncio.CancelledError) as error:
            return self._failed(item, error)
        self._resume(worker, item)

    def restore(self, worker, item, hit):
        ticket = item.borrow()
        self.fleet.spawn(self._restore(worker, item, hit, ticket))

    async def _restore(self, worker, item, hit, ticket):
        state = None
        try:
            policy = self.fleet.controller
            if policy:
                await policy.check(policy.admission(item, worker.provider.contract.context))
            async with worker.access:
                require(item.current(ticket), "Cancelled before prompt restore")
                state = worker.ownership.acquire(await worker.provider.restore(hit.payload, hit.length))
            row = Invocation(ticket, None, item.prompt[: hit.length], 0, item.stop)
            result = Outcome(ticket, state)
            delta = result.check(worker.provider.contract, row)
            if policy:
                await policy.authorize([row], [result], [delta], worker.provider.contract.context)
            item.commit(result, delta)
            self.fleet.metrics["prefix_hits"] += 1
            self.fleet.metrics["reused_tokens"] += delta
        except (Exception, asyncio.CancelledError) as error:
            worker.ownership.release(state)
            return self._failed(item, error)
        self._resume(worker, item)

    def _resume(self, worker, item):
        if self.fleet.codec and (item.next_owner is not None or item.offset == len(item.prompt)):
            self.fleet.handoff(item)
        else:
            worker.offer(item)

    def _failed(self, item, error):
        item.outstanding = None
        item.end("error", error)
        self.fleet.retire(item)
