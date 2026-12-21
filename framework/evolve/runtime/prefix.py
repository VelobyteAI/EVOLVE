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
    payload: bytes | None
    cost: int
    handle: object = None


def _key(tokens):
    return struct.pack(f"<{len(tokens)}I", *tokens)


def _lcp(a, b):
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


class Prefix:
    def __init__(self, fleet, controls, *, defer=True):
        self.fleet = fleet
        self.capacity = controls["kib"] * 1024
        self.minimum = controls["minimum"]
        self.limit = controls["entries"]
        self.defer = defer
        self.saved = OrderedDict()
        self.lengths = Counter()
        self.used = 0
        self.inflight = {}
        self.waiters = {}
        self.waiting_on = {}

    def _drop_entry(self, entry):
        if entry.handle is not None:
            self.fleet.instances[entry.owner].ownership.release(entry.handle)

    def clear(self):
        for entry in self.saved.values():
            self._drop_entry(entry)
        self.saved = OrderedDict()
        self.lengths = Counter()
        self.used = 0
        self.inflight = {}
        self.waiters = {}
        self.waiting_on = {}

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

    def match_inflight(self, prompt, extent):
        if not self.defer or not self.inflight or len(prompt) < self.minimum:
            return None
        best = None
        best_lcp = 0
        for leader in self.inflight.values():
            if leader.closed or leader.offset >= len(leader.prompt):
                continue
            if not self.fleet.instances[leader.owner].available:
                continue
            if not self.fleet.ledger.fits(leader.owner, extent):
                continue
            lcp = _lcp(leader.prompt, prompt)
            if lcp < self.minimum or lcp <= leader.offset or 4 * lcp >= self.capacity:
                continue
            if lcp > best_lcp:
                best_lcp = lcp
                best = leader
        return (best, best_lcp) if best is not None else None

    def route(self, prompt, extent):
        hit = self.find(prompt)
        if hit and not self.fleet.ledger.fits(hit.owner, extent):
            hit = None
        if hit:
            return hit, None, self.fleet.instances[hit.owner]
        deferred = self.match_inflight(prompt, extent)
        if deferred:
            return None, deferred, self.fleet.instances[deferred[0].owner]
        return None, None, None

    def track(self, item):
        if self.defer and len(item.prompt) >= self.minimum and 4 * len(item.prompt) < self.capacity:
            self.inflight[item.stream.id] = item

    def enqueue_waiter(self, leader, lcp, follower):
        lid = leader.stream.id
        self.waiters.setdefault(lid, []).append((lcp, follower))
        self.waiting_on[follower.stream.id] = lid
        self.fleet.metrics["prefix_deferred"] += 1

    def chunk_limit(self, item, chunk):
        rows = self.waiters.get(item.stream.id)
        if not rows:
            return chunk
        targets = [lcp for lcp, follower in rows if not follower.closed and lcp > item.offset]
        return min(chunk, min(targets) - item.offset) if targets else chunk

    def should_save(self, item):
        if item.offset == len(item.prompt):
            return True
        rows = self.waiters.get(item.stream.id)
        return bool(rows and any(not f.closed and lcp == item.offset for lcp, f in rows))

    def cancel_waiter(self, item):
        lid = self.waiting_on.pop(item.stream.id, None)
        if lid is None:
            return False
        rows = self.waiters.get(lid)
        if rows is not None:
            left = [(lcp, f) for lcp, f in rows if f.stream.id != item.stream.id]
            if left:
                self.waiters[lid] = left
            else:
                self.waiters.pop(lid, None)
        return True

    def _release_leader(self, item):
        lid = item.stream.id
        self.inflight.pop(lid, None)
        for _, follower in self.waiters.pop(lid, ()):
            self.waiting_on.pop(follower.stream.id, None)
            if not follower.closed:
                self.track(follower)
                self.fleet.instances[follower.owner].offer(follower)

    def retire(self, item):
        self.cancel_waiter(item)
        self._release_leader(item)

    def _wake(self, worker, leader_id, offset, entry):
        rows = self.waiters.get(leader_id)
        if not rows:
            return
        ready, keep = [], []
        for lcp, follower in rows:
            if follower.closed:
                self.waiting_on.pop(follower.stream.id, None)
            elif lcp == offset:
                self.waiting_on.pop(follower.stream.id, None)
                ready.append(follower)
            else:
                keep.append((lcp, follower))
        if keep:
            self.waiters[leader_id] = keep
        else:
            self.waiters.pop(leader_id, None)
        for follower in ready:
            if entry is not None and worker.available:
                self.restore(worker, follower, entry)
            else:
                self.track(follower)
                worker.offer(follower)

    def _insert(self, key, entry):
        if key in self.saved:
            old = self.saved.pop(key)
            self.used -= old.cost
            self.lengths[old.length] -= 1
            self._drop_entry(old)
        while self.used + entry.cost > self.capacity or len(self.saved) >= self.limit:
            _, removed = self.saved.popitem(last=False)
            self.used -= removed.cost
            self.lengths[removed.length] -= 1
            if not self.lengths[removed.length]:
                del self.lengths[removed.length]
            self._drop_entry(removed)
            self.fleet.metrics["prefix_evictions"] += 1
        self.saved[key] = entry
        self.used += entry.cost
        self.lengths[entry.length] += 1
        self.fleet.metrics["prefix_saved"] += 1

    def save(self, worker, item):
        length = item.offset
        if length < self.minimum or 4 * length >= self.capacity:
            self._wake(worker, item.stream.id, length, None)
            if length == len(item.prompt):
                self._release_leader(item)
            self._resume(worker, item)
            return
        ticket = item.borrow()
        self.fleet.spawn(self._save(worker, item, ticket))

    async def _save(self, worker, item, ticket):
        entry = None
        handle = None
        try:
            if hasattr(worker.provider, "clone"):
                async with worker.access:
                    require(item.current(ticket), "Cancelled before saving prompt")
                    handle = worker.ownership.acquire(await worker.provider.clone(item.state))
                require(item.current(ticket), "Cancelled during prompt clone")
                cost = 4 * ticket.offset + 64
                if cost <= self.capacity:
                    entry = Saved(worker.index, ticket.offset, None, cost, handle)
                    handle = None
                    self._insert(_key(item.prompt[: ticket.offset]), entry)
                else:
                    worker.ownership.release(handle)
                    handle = None
            else:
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
                    entry = Saved(worker.index, ticket.offset, payload, cost)
                    self._insert(_key(item.prompt[: ticket.offset]), entry)
            item.outstanding = None
        except (Exception, asyncio.CancelledError) as error:
            worker.ownership.release(handle)
            self._release_leader(item)
            return self._failed(item, error)
        self._wake(worker, item.stream.id, ticket.offset, entry)
        if ticket.offset == len(item.prompt):
            self._release_leader(item)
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
                if hit.handle is not None and hit.owner == worker.index:
                    state = worker.ownership.acquire(await worker.provider.clone(hit.handle))
                else:
                    state = worker.ownership.acquire(await worker.provider.restore(hit.payload, hit.length))
            row = Invocation(ticket, None, item.prompt[: hit.length], 0, item.stop)
            result = Outcome(ticket, state)
            delta = result.check(worker.provider.contract, row)
            if policy:
                (result,), (delta,) = await policy.authorize(
                    [row], [result], [delta], worker.provider.contract
                )
            item.commit(result, delta)
            self.fleet.metrics["prefix_hits"] += 1
            self.fleet.metrics["reused_tokens"] += delta
        except (Exception, asyncio.CancelledError) as error:
            worker.ownership.release(state)
            return self._failed(item, error)
        self._resume(worker, item)

    def _resume(self, worker, item):
        if item.assignment.codec and (item.next_owner is not None or item.offset == len(item.prompt)):
            self.fleet.handoff(item)
        else:
            worker.offer(item)

    def _failed(self, item, error):
        item.outstanding = None
        item.end("error", error)
        self.fleet.retire(item)
