import asyncio
from collections import Counter
from itertools import count

from ..library import Catalog, serving
from ..library.data import integer, require
from ..observation import probes
from . import routing
from .capacity import Ledger
from .group import leaves
from .instance import Instance
from .layout import bind
from .live import Selection
from .planning import capabilities as capabilities
from .planning import default_plan as default_plan
from .prefix import Prefix
from .programs import Programs, authorize
from .request import Busy, Request, ServingError, Stream
from .transfer import Transfer


class Fleet:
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
        members = [id(p) for item in providers for p in leaves(item)]
        require(len(set(members)) == len(members), "Each instance needs its own provider")
        plan = plan or default_plan(catalog, context=context)
        bound = bind(catalog, providers, plan, private=private)
        self.programs = controller if isinstance(controller, Programs) else None
        self.controller = self.programs.policy if self.programs else controller
        authorize(self.programs, bound, catalog)
        self.current = Selection.from_plan(bound)
        self.private = private
        self.control = None
        self.observer = None
        prefill = bound.parameters("prefill")
        self.prefix = Prefix(self, prefill) if "kib" in prefill else None
        self.instances = tuple(Instance(self, i, p) for i, p in enumerate(providers))
        self.max_requests = integer(max_requests, minimum=1, maximum=65536)
        self.ledger = Ledger(providers, (self.current,))
        self._sequence = probes.requests if probes.active else count(1)
        self._round = count()
        self._requests = {}
        self._tasks = set()
        self.fault = None
        self.metrics = Counter()
        self.training = None
        self.paused = False
        self.closed = False

    @property
    def plan(self):
        return self.current.plan

    @property
    def ready(self):
        if self.closed or self.paused or self.fault is not None:
            return False
        if self.training is not None and self.training.phase != "serving":
            return False
        if self.programs and not self.programs.ready:
            return False
        if self.controller and not self.controller.ready:
            return False
        return self.supports(self.current)

    def supports(self, selection):
        return sum(i.available for i in self.instances) >= (2 if selection.codec else 1)

    def _select(self, prompt, selection, *, exclude=None, extent=None):
        options = [
            i
            for i in self.instances
            if i.available and i.index != exclude and (extent is None or self.ledger.fits(i.index, extent))
        ]
        return self._prefer(prompt, selection, options)

    def _prefer(self, prompt, selection, options):
        if not options:
            raise Busy("No eligible instance")
        return routing.prefer(options, prompt, selection.policy, lambda i: (i.load, i.index), self._round)

    def spawn(self, work):
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def fail(self, error):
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
        begin = probes.now()
        if not self.ready:
            raise Busy("No eligible placement for the serving plan")
        if len(self._requests) >= self.max_requests:
            raise Busy("Fleet full")
        prompt, stop = tuple(prompt), tuple(stop)
        self.contract.tokens(prompt)
        self.contract.tokens(stop)
        require(len(stop) <= 65536, "Too many stop tokens")
        integer(limit, minimum=1, maximum=self.contract.context)
        require(
            prompt and len(prompt) + limit <= self.contract.context, "Invalid prompt or context overflow"
        )
        extent = len(prompt) + limit
        hit, deferred, worker = self.prefix.route(prompt, extent) if self.prefix else (None, None, None)
        worker = worker or self._select(prompt, self.current, extent=extent)
        stream = Stream(next(self._sequence), limit, self.cancel)
        item = Request(stream, worker.index, prompt, limit, frozenset(stop))
        item.started_ns = begin
        item.assignment = self.current
        self.ledger.reserve(item, self.instances)
        probes.route(begin, item, item.owner, 1)
        if self.observer:
            self.observer.begin(item)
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
        elif deferred:
            self.prefix.enqueue_waiter(deferred[0], deferred[1], item)
        elif "@program" in item.assignment.plan.parameters("route"):
            self.prefix and self.prefix.track(item)
            self.spawn(routing.assign(self, item, worker))
        else:
            self.prefix and self.prefix.track(item)
            worker.offer(item)
        return stream

    async def generate(self, prompt, *, limit, stop=()):
        async with self.submit(prompt, limit=limit, stop=stop) as stream:
            return tuple([token async for token in stream])

    def cancel(self, request):
        item = self._requests.get(request)
        if item:
            item.end("cancelled")
            if self.prefix and self.prefix.cancel_waiter(item) and item.outstanding is None:
                self.retire(item)

    def retire(self, item):
        require(item.closed and item.outstanding is None, "Cannot free borrowed state")
        self.prefix and self.prefix.retire(item)
        worker = self.instances[item.owner]
        worker.ownership.release(item.state)
        item.state = None
        worker.load -= 1
        self._requests.pop(item.stream.id)
        self.ledger.release(item)
        self.metrics["retired"] += 1
        if self.observer:
            self.observer.finish(item)
        probes.completed(item)
        item.finished.set()

    def request_move(self, request, destination):
        integer(destination, minimum=0, maximum=len(self.instances) - 1)
        item = self._requests.get(request)
        require(item and not item.closed, "Request already closed")
        require(item.assignment.codec is not None, "Select a plan with portable handoff")
        require(not item.moving and item.next_owner is None, "Transfer already pending")
        require(
            item.owner != destination and self.instances[destination].available, "Ineligible destination"
        )
        self.ledger.bind(item, destination, moving=True)
        item.next_owner = destination

    def handoff(self, item):
        item.moving = True
        ticket = item.borrow()
        self.spawn(self._move(item, ticket))

    async def _move(self, item, ticket):
        begin = probes.now()
        source = self.instances[ticket.owner]
        candidate = None
        destination = None
        try:
            destination = await routing.destination(self, item)
            item.next_owner = None
            if not destination.available:
                raise ServingError("Destination unavailable")
            async with source.access:
                require(item.current(ticket), "Transfer cancelled before export")
                transfer = await Transfer.export(source.provider, item.state, ticket, item.assignment.codec)
            if self.controller:
                from .controller import ticket_fields

                bound = Transfer.limit(destination.provider.contract, item.assignment.codec)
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
                    await transfer.restore(destination.provider, ticket, item.assignment.codec)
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
            probes.route(begin, item, ticket.owner, 3)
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
            await asyncio.wait(pending)
            for task in pending:
                self._finished(task)
        if self.prefix:
            self.prefix.clear()
        if self.fault is not None:
            raise ServingError("Fleet failed, rebuild before serving or training") from self.fault
        require(not self._requests, "Request failed to reach a terminal state")
        self.ledger.check()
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
