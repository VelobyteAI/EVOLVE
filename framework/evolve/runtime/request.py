import asyncio
from dataclasses import dataclass, field
from time import monotonic_ns

from ..library.data import require
from ..observation import probes
from .contract import Invocation, Ticket


class ServingError(RuntimeError):
    pass


class Busy(ServingError):
    pass


@dataclass(frozen=True, slots=True)
class End:
    reason: str
    error: Exception | None = None


class Stream:
    def __init__(self, request_id, limit, cancel):
        self.id = request_id
        self._queue = asyncio.Queue(maxsize=limit + 1)
        self._cancel = cancel
        self.result = None
        self.link_steps = False
        self.step = 0
        self._reading = False

    def cancel(self):
        self._cancel(self.id)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.cancel()

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.result is not None:
            raise StopAsyncIteration
        require(not self._reading, "Concurrent reads on a single-consumer stream")
        self._reading = True
        try:
            item = await self._queue.get()
        except asyncio.CancelledError:
            self.cancel()
            raise
        finally:
            self._reading = False
        if isinstance(item, End):
            self.result = item
            if item.error:
                raise ServingError(str(item.error)) from item.error
            raise StopAsyncIteration
        if type(item) is tuple:
            item, self.step = item
        return item


@dataclass(slots=True)
class Request:
    stream: Stream
    owner: int
    prompt: tuple
    limit: int
    stop: frozenset
    offset: int = 0
    epoch: int = 0
    state: object = None
    outstanding: Ticket | None = None
    closed: bool = False
    next_owner: int | None = None
    moving: bool = False
    admission: tuple | None = None
    assignment: object = None
    started_ns: int = 0
    first_ns: int = 0
    reason: str | None = None
    finished: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def ticket(self):
        return Ticket(self.stream.id, self.owner, self.epoch, self.offset)

    @property
    def generated(self):
        return max(0, self.offset - len(self.prompt))

    def borrow(self):
        require(not self.closed and self.outstanding is None, "State unavailable")
        self.outstanding = self.ticket
        return self.outstanding

    def issue(self, chunk, quantum):
        prompt = self.prompt[self.offset : self.offset + chunk]
        grant = 0 if prompt else min(quantum, self.limit - self.generated)
        return Invocation(self.borrow(), self.state, prompt, grant, self.stop)

    def current(self, ticket):
        return not self.closed and self.outstanding == ticket == self.ticket

    def commit(self, outcome, delta):
        require(self.current(outcome.ticket), "Stale completion")
        previous = self.state
        self.state = outcome.state
        self.offset += delta
        self.outstanding = None
        if outcome.tokens and self.started_ns and not self.first_ns:
            self.first_ns = monotonic_ns()
        step = probes.CURRENT.get() if self.stream.link_steps else 0
        for token in outcome.tokens:
            self.stream._queue.put_nowait((token, step) if step else token)
        return previous

    def move(self, ticket, owner, new_state):
        require(self.current(ticket) and new_state is not None, "Invalid transfer")
        old = self.state
        self.owner = owner
        self.epoch += 1
        self.outstanding = None
        self.state = new_state
        return old

    def end(self, reason, error=None):
        if not self.closed:
            self.closed = True
            self.reason = reason
            self.epoch += 1
            self.stream._queue.put_nowait(End(reason, error))
