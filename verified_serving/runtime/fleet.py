"""The fleet makes placement decisions while each instance owns a bounded step loop."""

import asyncio
from collections import Counter
from itertools import count

from ..library import PIPELINE, Catalog, serving
from ..library.data import integer, require
from ..library.index import Binder
from .instance import Instance
from .prefix import Prefix
from .request import Busy, Request, ServingError, Stream
from .transfer import Transfer


def capabilities(providers, *, private=False):
    require(len(providers) > 0, "Provide at least one callable")
    facts = set()
    if len(providers) > 1:
        facts.add("fleet")
    wire = providers[0].contract.wire_id
    if wire is not None and all(p.contract.wire_id == wire for p in providers):
        facts.add("portable")
    if private and all(p.contract.reusable for p in providers):
        facts.add("reusable")
    if all(p.contract.capacity == 1 for p in providers):
        facts.add("batch.one")
    for kind in ("cpu", "cuda"):
        if all(p.device.split(":")[0] == kind for p in providers):
            facts.add(kind)
    return facts


def default_plan(catalog, *, migrate=False, context=(), reuse=False):
    search = Binder(catalog)
    choices = [
        search.choice("prefix.placement" if reuse else "placement"),
        search.choice("prefill.reuse" if reuse else "prefill.blocks"),
        search.choice("migrate" if migrate else "local"),
        search.choice("generation"),
    ]
    return search.compose(PIPELINE, choices, context=context)


class Fleet:
    """State transitions are serialized by one event loop. Await only at ownership fences."""

    def __init__(
        self, catalog: Catalog, providers, plan=None, *, max_requests=256, controller=None, private=False
    ):
        require(catalog.basis.id == serving().id, "Unknown serving basis")
        context = capabilities(providers, private=private)
        self.contract = providers[0].contract
        require(
            all(p.contract.service_id == self.contract.service_id for p in providers),
            "Incompatible replica contracts",
        )
        require(len({id(p) for p in providers}) == len(providers), "Each instance needs its own provider")
        plan = plan or default_plan(catalog, context=context)
        bound = Binder(catalog).compose(PIPELINE, plan.choices, context=context)
        bound = bound.refinement(plan)
        require(plan.id == bound.id, "Unverified serving plan")
        self.controller = controller
        self.plan = bound
        (_, route), (_, prefill), (_, transfer), (_, decode) = bound.calls
        self.prefix = Prefix(self, prefill) if "kib" in prefill else None
        self.policy = route["policy"]
        self.mode = prefill["mode"]
        self.chunk = prefill["tokens"]
        self.codec = transfer.get("codec")
        self.quantum = decode["quantum"]
        self.instances = tuple(Instance(self, i, p) for i, p in enumerate(providers))
        self.max_requests = integer(max_requests, minimum=1, maximum=65536)
        self._sequence = count(1)
        self._round = 0
        self._requests = {}
        self._tasks = set()
        self.fault = None
        self.metrics = Counter()
        self.training = None
        self.paused = False
        self.closed = False

    @property
    def ready(self):
        """The selected plan needs an eligible receiver for every mandatory handoff."""
        if self.closed or self.paused or self.fault is not None:
            return False
        if self.training is not None and self.training.phase != "serving":
            return False
        if self.controller and not self.controller.ready:
            return False
        return sum(i.available for i in self.instances) >= (2 if self.codec else 1)

    def _select(self, prompt, *, exclude=None):
        options = [i for i in self.instances if i.available and i.index != exclude]
        if not options:
            raise Busy("No eligible instance")
        if self.policy == "least_loaded":
            return min(options, key=lambda i: (i.load, i.index))
        if self.policy == "affinity":
            return options[hash(prompt[:64]) % len(options)]
        result = options[self._round % len(options)]
        self._round += 1
        return result

    def spawn(self, work):
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def fail(self, error):
        """Stop the installation on an invariant failure. Never retry an uncertain release."""
        if self.fault is not None:
            return
        self.fault = error
        self.paused = True
        self.metrics["fatal_errors"] += 1
        for item in self._requests.values():
            item.end("error", error)

    def _finished(self, task):
        if task not in self._tasks:
            return
        self._tasks.remove(task)
        try:
            task.result()
        except (Exception, asyncio.CancelledError) as error:
            self.fail(error)

    def submit(self, prompt, *, limit, stop=()):
        asyncio.get_running_loop()
        if not self.ready:
            raise Busy("No eligible placement for the serving plan")
        if len(self._requests) >= self.max_requests:
            raise Busy("Fleet full")
        prompt, stop = tuple(prompt), tuple(stop)
        self.contract.tokens(prompt)
        self.contract.tokens(stop)
        integer(limit, minimum=1, maximum=self.contract.context)
        require(
            prompt and len(prompt) + limit <= self.contract.context, "Invalid prompt or context overflow"
        )
        hit = self.prefix.find(prompt) if self.prefix else None
        worker = self.instances[hit.owner] if hit else self._select(prompt)
        stream = Stream(next(self._sequence), limit, self.cancel)
        item = Request(stream, worker.index, prompt, limit, frozenset(stop))
        if self.controller:
            asleep = self.training is not None and self.training.phase != "serving"
            item.admission = (
                len(self._requests),
                self.max_requests,
                int(self.paused or worker.draining),
                int(asleep),
            )
        self._requests[stream.id] = item
        self.metrics["admitted"] += 1
        worker.load += 1
        if hit:
            self.prefix.restore(worker, item, hit)
        else:
            worker.offer(item)
        return stream

    async def generate(self, prompt, *, limit, stop=()):
        async with self.submit(prompt, limit=limit, stop=stop) as stream:
            return tuple([token async for token in stream])

    def cancel(self, request):
        item = self._requests.get(request)
        if item:
            # The worker retires borrowed state after its completion fence.
            item.end("cancelled")

    def retire(self, item):
        require(item.closed and item.outstanding is None, "Cannot free borrowed state")
        worker = self.instances[item.owner]
        worker.ownership.release(item.state)
        item.state = None
        worker.load -= 1
        self._requests.pop(item.stream.id)
        self.metrics["retired"] += 1
        item.finished.set()

    def request_move(self, request, destination):
        """Fence a migration at the next committed state. A finished request wins the race."""
        require(self.codec is not None, "Select a plan with portable handoff")
        integer(destination, minimum=0, maximum=len(self.instances) - 1)
        item = self._requests.get(request)
        require(item and not item.closed, "Request already closed")
        require(not item.moving and item.next_owner is None, "Transfer already pending")
        require(
            item.owner != destination and self.instances[destination].available, "Ineligible destination"
        )
        item.next_owner = destination

    def handoff(self, item):
        item.moving = True
        ticket = item.borrow()
        self.spawn(self._move(item, ticket))

    async def _move(self, item, ticket):
        source = self.instances[ticket.owner]
        candidate = None
        destination = None
        try:
            destination = (
                self.instances[item.next_owner]
                if item.next_owner is not None
                else self._select(item.prompt, exclude=source.index)
            )
            item.next_owner = None
            if not destination.available:
                raise ServingError("Destination unavailable")
            async with source.access:
                require(item.current(ticket), "Transfer cancelled before export")
                transfer = await Transfer.export(source.provider, item.state, ticket, self.codec)
            if self.controller:
                from .controller import ticket_fields

                bound = Transfer.limit(destination.provider.contract, self.codec)
                move = (
                    10,
                    ticket.epoch,
                    source.index,
                    destination.index,
                    len(self.instances),
                    len(transfer.payload),
                    bound,
                )
                await self.controller.check(
                    [
                        ((3, *ticket_fields(item.ticket), *ticket_fields(ticket)), item.current(ticket)),
                        (move, ticket.epoch + 1),
                    ]
                )
            require(item.current(ticket), "Transfer cancelled during export")
            async with destination.access:
                require(item.current(ticket) and destination.available, "Transfer cancelled before restore")
                candidate = destination.ownership.acquire(
                    await transfer.restore(destination.provider, ticket, self.codec)
                )
            if not item.current(ticket) or not destination.available:
                raise ServingError("Cancelled or destination draining")
            old = item.move(ticket, destination.index, candidate)
            candidate = None
            item.moving = False
            destination.load += 1
            source.load -= 1
            source.ownership.release(old)
            self.metrics["transfers"] += 1
            self.metrics["encoded_bytes"] += len(transfer.payload)
            legs = int(hasattr(source.provider, "export_packet")) + int(
                hasattr(destination.provider, "restore_packet")
            )
            self.metrics["worker_payload_bytes"] += legs * len(transfer.payload)
            destination.offer(item)
        except (Exception, asyncio.CancelledError) as error:
            if candidate is not None:
                destination.ownership.release(candidate)
            item.outstanding = None
            item.end("error", error)
            self.retire(item)

    async def drain(self, *, cancel=False):
        self.paused = True
        if cancel:
            for item in self._requests.values():
                item.end("cancelled")
        while self._tasks:
            pending = tuple(self._tasks)
            # Cancelling a drain waiter must never cancel the workers that
            # hold borrowed handles. A subsequent drain can finish waiting.
            await asyncio.wait(pending)
            for task in pending:
                self._finished(task)
        if self.prefix:
            self.prefix.clear()
        if self.fault is not None:
            raise ServingError("Fleet failed, rebuild before serving or training") from self.fault
        require(not self._requests, "Request failed to reach a terminal state")
        require(all(not w.ownership.held for w in self.instances), "Unreleased provider handles")
        for worker in self.instances:
            barrier = getattr(worker.provider, "release_barrier", None)
            if barrier is not None:
                try:
                    await barrier()
                except Exception as error:
                    self.fail(error)
                    raise ServingError("Provider did not confirm release") from error

    async def close(self):
        self.closed = True
        await self.drain(cancel=True)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.close()
