import asyncio
from collections import deque

from ..observation import probes
from .binding import placement
from .ownership import Ownership


class Instance:
    def __init__(self, fleet, index, provider):
        self.fleet = fleet
        self.index = index
        self.provider = provider
        self.invoke = placement(provider, index)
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
            if item.assignment.mode == "direct" and item.offset < len(item.prompt):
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
                await asyncio.sleep(0)
        finally:
            self.working = False

    async def _execute(self, batch):
        fleet = self.fleet
        begin = probes.now()
        probes.enter(begin)
        rows = tuple(
            item.issue(
                fleet.prefix.chunk_limit(item, item.assignment.chunk) if fleet.prefix else item.assignment.chunk,
                item.assignment.quantum,
            )
            for item in batch
        )
        self.steps += 1
        self.rows += len(rows)
        self.prompt_rows += sum(bool(row.prompt) for row in rows)
        results = ()
        acquired = False
        try:
            if fleet.programs:
                rows = await fleet.programs.apply(batch, rows)
            if fleet.controller:
                await fleet.controller.grant(
                    batch,
                    rows,
                    batch[0].assignment.chunk,
                    batch[0].assignment.quantum,
                    self.provider.contract,
                )
            prepared = probes.now()
            async with self.access:
                dispatched = probes.now()
                results = await self.invoke(rows, (item.assignment for item in batch))
                received = probes.now()
                deltas = self.ownership.accept(rows, results)
                acquired = True
            if fleet.controller:
                results, deltas = await fleet.controller.authorize(
                    rows, results, deltas, self.provider.contract
                )
        except (Exception, asyncio.CancelledError) as error:
            if acquired:
                for outcome in results:
                    self.ownership.release(outcome.state)
            probes.mark(8, begin, batch[0].stream.id, len(batch))
            probes.enter(0)
            self._failed(batch, error)
            return

        if probes.expanded and len(batch) > 1:
            for item in batch:
                probes.emit(4, begin, received, item.stream.id, begin, self.index, item.assignment.trace)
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
            elif fleet.prefix and fleet.prefix.should_save(item):
                fleet.prefix.save(self, item)
            elif item.assignment.codec and (item.next_owner is not None or item.offset == len(item.prompt)):
                fleet.handoff(item)
            else:
                self.offer(item)

        probes.step(begin, prepared, dispatched, received, batch[0].stream.id, self.index, len(batch))
        probes.enter(0)

    def _failed(self, batch, error):
        for item in batch:
            item.end("error", error)
            item.outstanding = None
            self.fleet.retire(item)
