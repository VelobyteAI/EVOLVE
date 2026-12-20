from contextlib import contextmanager
from contextvars import ContextVar
from itertools import count
from threading import Lock
from time import monotonic_ns as now

from ..library.data import integer, require, symbol

try:
    from _evolve_probe import emit, record_step
except ModuleNotFoundError as error:
    if error.name != "_evolve_probe":
        raise
    emit = None


CURRENT = ContextVar("evolve_step", default=0)
REASONS = {"stop": 1, "length": 2, "cancelled": 3, "error": 4}
KINDS = {
    4: "membership",
    5: "sse",
    6: "offload",
    7: "restore",
    8: "fault",
    9: "launch",
    10: "h2d",
    11: "d2h",
    12: "device",
    13: "idle",
    14: "trial",
}
requests = count(1)
expanded = False
active = False
observers = ()


class ProbeApi:
    def __init__(self):
        self.labels = {}
        self.observers = ()

    def declare(self, name, *, unit="ns", clock="monotonic", source="host"):
        label = dict(name=symbol(name), unit=symbol(unit), clock=symbol(clock), source=symbol(source))
        if name in self.labels:
            other = self.labels[name]
            require(other[1] == label, "Conflicting probe")
            return other[0]
        code = 256 + len(self.labels)
        require(code < 65536, "Too many probes")
        return self.labels.setdefault(name, (code, label))[0]

    def counter(self, code, value, *, step=None, request=0, lane=0):
        tick = now()
        return bool(
            active
            and emit(
                integer(code, minimum=256),
                tick,
                tick,
                request,
                CURRENT.get() if step is None else step,
                lane,
                value,
            )
        )

    @contextmanager
    def span(self, code, *, step=None, request=0, lane=0):
        if not active:
            yield
            return
        identifier = CURRENT.get() if step is None else step
        start = now()
        try:
            yield
        finally:
            emit(integer(code, minimum=256), start, now(), request, identifier, lane)

    def schema(self):
        return {str(k): v for k, v in self.labels.values()}


probes = ProbeApi()


def mark(kind, started, request=0, value=0, *, step=None):
    if active:
        emit(kind, started, now(), request, CURRENT.get() if step is None else step, 0, value)


def enter(tick):
    if active:
        CURRENT.set(tick)


def step(start, prepared, dispatched, returned, request, lane, count):
    if active:
        record_step(start, prepared, dispatched, returned, request, lane, count)


def route(begin, item, origin, event):
    if active:
        emit(
            3, begin, now(), item.stream.id, 0, item.owner, event, origin, item.epoch, item.assignment.trace
        )


def completed(item):
    if active:
        emit(
            2,
            item.started_ns,
            now(),
            item.stream.id,
            0,
            item.owner,
            item.first_ns,
            len(item.prompt),
            item.generated,
            REASONS[item.reason],
        )


def intercept(device):
    if observers:
        return [fn(device, CURRENT.get()) for fn in observers]
    return ()


def finish(pending):
    for slot in pending:
        if slot is not None:
            slot()


class Intervals:
    def __init__(self, output_dir):
        self.origins = {}
        self.last = {}
        self.lock = Lock()
        self.calls = 0

    def publish(self, key, start, end, step, kind):
        device, stream = key
        with self.lock:
            self.calls += 1
            previous = self.last.get(key)
            self.last[key] = max(end, previous or 0)
            emit(12, start, end, 0, step, device, end - start, kind, stream)
            if previous is not None and start >= previous:
                emit(13, previous, start, 0, step, device, start - previous, kind, stream)

    def stop(self):
        return dict(
            invocations=self.calls, clock="stream", scope="Time between recorded events on one stream"
        )
