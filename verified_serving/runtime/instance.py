"""One logical instance may bind a single device or a group of devices."""

import asyncio
from collections import deque

from .ownership import Ownership


class Instance:
    """One fair FIFO pass per batch. Requeue survivors behind waiting work."""

    def __init__(self, fleet, index, provider):
        self.fleet = fleet
        self.index = index
        self.provider = provider
        self.queue = deque()
        self.access = asyncio.Lock()
        self.ownership = Ownership(provider, fleet.fail)
        self.draining = False
        self.working = False
        self.load = 0
        self.steps = 0
        self.rows = 0
        self.prompt_rows = 0

    @property
    def available(self):
        return not self.draining and not getattr(self.provider, "closed", False)

    def offer(self, request):
        if request.closed:
            self.fleet.retire(request)
            return
        self.queue.append(request)
        if not self.working:
            self.working = True
            self.fleet.spawn(self._pump())

    def _batch(self):
        batch = []
        limit = self.provider.contract.capacity
        while self.queue and len(batch) < limit:
            item = self.queue[0]
            if item.closed:
                self.queue.popleft()
                self.fleet.retire(item)
                continue
            if self.fleet.mode == "direct" and item.offset < len(item.prompt):
                if batch:
                    break
                limit = 1
            self.queue.popleft()
            batch.append(item)
        return batch

    async def _pump(self):
        try:
            while self.queue:
                batch = self._batch()
                if batch:
                    await self._execute(batch)
                # A synchronous CPU provider must not monopolize the event loop.
                await asyncio.sleep(0)
        finally:
            self.working = False

    async def _execute(self, batch):
        fleet = self.fleet
        rows = tuple(item.issue(fleet.chunk, fleet.quantum) for item in batch)
        self.steps += 1
        self.rows += len(rows)
        self.prompt_rows += sum(bool(row.prompt) for row in rows)
        results = ()
        acquired = False
        try:
            if fleet.controller:
                await fleet.controller.grant(
                    batch, rows, fleet.chunk, fleet.quantum, self.provider.contract
                )
            async with self.access:
                results = await self.provider.step(rows)
                deltas = self.ownership.accept(rows, results)
                acquired = True
            if fleet.controller:
                await fleet.controller.authorize(rows, results, deltas, self.provider.contract.context)
        except (Exception, asyncio.CancelledError) as error:
            if acquired:
                for outcome in results:
                    self.ownership.release(outcome.state)
            self._failed(batch, error)
            # A provider may cancel this individual operation. Do not
            # strand unrelated work behind the failed batch.
            return

        for item, result, delta in zip(batch, results, deltas, strict=True):
            if not item.current(result.ticket):
                self.ownership.release(result.state)
                item.outstanding = None
                fleet.retire(item)
                continue
            previous = item.commit(result, delta)
            self.ownership.release(previous)
            if result.tokens and result.tokens[-1] in item.stop:
                item.end("stop")
            elif item.generated == item.limit:
                item.end("length")
            if item.closed:
                fleet.retire(item)
            elif fleet.prefix and item.offset == len(item.prompt):
                fleet.prefix.save(self, item)
            elif fleet.codec and (item.next_owner is not None or item.offset == len(item.prompt)):
                fleet.handoff(item)
            else:
                self.offer(item)

    def _failed(self, batch, error):
        for item in batch:
            item.end("error", error)
            item.outstanding = None
            self.fleet.retire(item)
