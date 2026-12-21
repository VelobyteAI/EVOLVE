import asyncio
from collections import Counter, deque
from dataclasses import dataclass
from itertools import count

from ..library.data import integer, require
from ..library.index import Binder, Plan
from ..observation import probes
from .capacity import limits
from .group import leaves
from .ownership import Ownership
from .planning import capabilities
from .program_host import ProgramHost
from .request import Busy, Request, ServingError, Stream
from .serving_caps import ServingCapabilities


@dataclass(frozen=True, slots=True)
class _SelectionView:
    plan: Plan

    @property
    def id(self):
        return self.plan.id


class ServingHost:
    def __init__(
        self, catalog, providers, choice, *, max_requests=256, private=False, controller=None
    ):
        require(len(providers) > 0, "Provide at least one callable")
        self.catalog = catalog
        self.providers = tuple(providers)
        self.contract = self.providers[0].contract
        require(
            all(p.contract.service_id == self.contract.service_id for p in self.providers),
            "Incompatible replica contracts",
        )
        members = [id(p) for item in self.providers for p in leaves(item)]
        require(len(set(members)) == len(members), "Each instance needs its own provider")
        resolved = catalog.resolve(choice.entry, choice.parameters)
        family = resolved.family
        require(
            family.program is not None and family.program.mode == "reactive",
            "ServingHost requires a reactive program",
        )
        binder = Binder(catalog)
        bound = binder.choice(family.id, resolved.values)
        context = capabilities(self.providers, private=private)
        self.plan = binder.compose(family.pattern, [bound], context=context)
        self.current = _SelectionView(self.plan)
        self.private = private
        self.max_requests = integer(max_requests, minimum=1, maximum=65536)
        self.ownerships = tuple(Ownership(p, self.fail) for p in self.providers)
        self.locks = tuple(asyncio.Lock() for _ in self.providers)
        self._sequence = probes.requests if probes.active else count(1)
        self._requests = {}
        self._inbox = deque()
        self._wakeup = asyncio.Event()
        self._state_owners = {}
        self._exports = {}
        self._stop_hits = set()
        self._errored = set()
        self._tainted_reqs = set()
        self._runner = None
        self.metrics = Counter()
        self.fault = None
        self.paused = False
        self.closed = False
        self.control = None
        self.observer = None
        self.controller = controller
        approved = frozenset(context) & family.needs
        contract_fn = getattr(catalog, "contract", None) or getattr(
            getattr(catalog, "selection", None), "contract", None
        )
        active_basis = contract_fn(family) if contract_fn else catalog.basis
        caps = ServingCapabilities(self, approved=approved).scoped_handlers(active_basis)
        self.host = ProgramHost(catalog, bound, caps, cleanup=self._cleanup, context=context)

    @classmethod
    def from_plan(
        cls, catalog, providers, plan_or_choice, *, max_requests=256, private=False, controller=None
    ):
        if isinstance(plan_or_choice, Plan):
            require(len(plan_or_choice.choices) == 1, "Reactive serving uses one root program")
            choice = plan_or_choice.choices[0]
            locks = plan_or_choice.locks
        else:
            choice = plan_or_choice
            locks = ()
        service = cls(
            catalog, providers, choice, max_requests=max_requests, private=private, controller=controller
        )
        if locks:
            service.plan = service.plan.restrict(locks)
            service.current = _SelectionView(service.plan)
        return service

    @property
    def ready(self):
        return (
            not self.closed
            and not self.paused
            and self.fault is None
            and (self.controller is None or getattr(self.controller, "ready", True))
            and any(not getattr(p, "closed", False) for p in self.providers)
        )

    def fail(self, error):
        if self.fault is not None:
            return
        self.fault = error
        self.paused = True
        self.metrics["fatal_errors"] += 1
        for item in list(self._requests.values()):
            item.end("error", error)
            item.finished.set()
        self._wakeup.set()

    def _cleanup(self, tag, payload):
        if tag == "state":
            meta = self._state_owners.pop(id(payload), None)
            if meta is not None:
                worker = meta[0]
                if id(payload) in self.ownerships[worker].held:
                    self.ownerships[worker].release(payload)
        elif tag == "request":
            payload.outstanding = None
            if not payload.closed:
                payload.end("error", self.fault or ServingError("Program terminated early"))
            self._requests.pop(payload.stream.id, None)
            self._stop_hits.discard(payload.stream.id)
            self._errored.discard(payload.stream.id)
            self._tainted_reqs.add(payload.stream.id)
            payload.finished.set()
        elif tag == "outcome":
            payload[0].outstanding = None

    def _ensure_started(self):
        if self._runner is None:
            self._runner = asyncio.create_task(self._drive())

    async def _drive(self):
        try:
            await self.host.run({})
        except (Exception, asyncio.CancelledError) as error:
            self.fail(error)
        finally:
            self.host.release_all()
            self._inbox.clear()
            if self._requests or (not self.paused and not self.closed and self.fault is None):
                self.fail(ServingError("Serving program terminated unexpectedly"))
            self._wakeup.set()

    def submit(self, prompt, *, limit, stop=()):
        if not self.ready:
            raise Busy("ServingHost unavailable")
        cap_limit = min(
            self.max_requests,
            sum(getattr(p, "request_limit", None) or self.max_requests for p in self.providers),
        )
        if len(self._requests) >= cap_limit:
            raise Busy("ServingHost full")
        prompt, stop = tuple(prompt), tuple(stop)
        self.contract.tokens(prompt)
        self.contract.tokens(stop)
        require(len(stop) <= 65536, "Too many stop tokens")
        integer(limit, minimum=1, maximum=self.contract.context)
        require(prompt and len(prompt) + limit <= self.contract.context, "Prompt or context overflow")
        extent = len(prompt) + limit
        if all(any(c.needed(extent) > c.total for c in limits(p)) for p in self.providers):
            raise Busy("Request exceeds worker state capacity")
        stream = Stream(next(self._sequence), limit, self.cancel)
        item = Request(stream, 0, prompt, limit, frozenset(stop))
        item.started_ns = probes.now()
        item.assignment = self.current
        self._requests[stream.id] = item
        self._inbox.append(item)
        self.metrics["admitted"] += 1
        self._ensure_started()
        self._wakeup.set()
        return stream

    async def generate(self, prompt, *, limit, stop=()):
        async with self.submit(prompt, limit=limit, stop=stop) as stream:
            return tuple([token async for token in stream])

    def cancel(self, request_id):
        item = self._requests.get(request_id)
        if item and request_id not in self._stop_hits and not (
            item.generated == item.limit and item.outstanding is None
        ):
            item.end("cancelled")
            self._tainted_reqs.add(request_id)
            self._wakeup.set()

    async def drain(self, *, cancel=False):
        self.paused = True
        if cancel:
            for item in self._requests.values():
                if item.stream.id not in self._stop_hits and not (
                    item.generated == item.limit and item.outstanding is None
                ):
                    item.end("cancelled")
                    self._tainted_reqs.add(item.stream.id)
        self._wakeup.set()
        if self._runner is not None:
            try:
                await self._runner
            except (Exception, asyncio.CancelledError):
                pass
            self._runner = None
        if self.fault is not None:
            raise ServingError("ServingHost failed") from self.fault
        require(not self._requests, "Requests failed to reach terminal state")
        require(all(not own.held for own in self.ownerships), "Unreleased provider handles")
        for p in self.providers:
            if barrier := getattr(p, "release_barrier", None):
                await barrier()

    async def close(self):
        self.closed = True
        await self.drain(cancel=True)

    async def __aenter__(self):
        self._ensure_started()
        return self

    async def __aexit__(self, *_):
        await self.close()
