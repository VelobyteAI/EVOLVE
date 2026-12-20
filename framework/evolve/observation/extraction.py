import asyncio
import json
from time import monotonic_ns

from ..library.data import require
from . import probes


class Extraction:
    def __init__(self, trace, providers):
        self.trace = trace
        self.providers = providers
        self.handles = []
        self.window = None
        self.serial = 0
        self.lock = asyncio.Lock()

    def status(self):
        return dict(
            active=self.window is not None,
            windows=self.serial,
            providers=[name for name, _ in self.providers],
            trace=self.trace.root.name,
            recorder=self.trace.status(),
        )

    def start(self):
        require(self.window is None, "A window is active")
        require(self.serial < 4096, "Profiling window limit reached")
        self.serial += 1
        self.window = self.trace.root / f"window-{self.serial:04d}"
        self.window.mkdir(mode=0o700)
        self.begin = monotonic_ns()
        try:
            for name, rule in self.providers:
                handle = rule["run"](output_dir=self.window)
                self.handles.append((name, rule["method"], handle))
            probes.expanded = True
            probes.observers = tuple(h.intercept for _, _, h in self.handles if hasattr(h, "intercept"))
        except BaseException:
            self.stop()
            raise
        return self.status()

    def stop(self):
        require(self.window is not None, "No active window")
        probes.expanded = False
        probes.observers = ()
        result = {}
        while self.handles:
            name, method, handle = self.handles.pop()
            try:
                result[name] = dict(method=method, values=handle.stop())
            except (RuntimeError, ValueError, OSError) as error:
                result[name] = dict(method=method, error=type(error).__name__)
        directory = self.window
        self.window = None
        record = dict(begin_ns=self.begin, end_ns=monotonic_ns(), providers=result)
        (directory / "result.json").write_text(json.dumps(record, allow_nan=False))
        require(
            all("error" not in r for r in result.values()),
            "Some providers failed. Inspect the local result.",
        )
        return self.status()

    def dump(self):
        file = self.trace.dump()
        artifacts = [
            str(p.relative_to(self.trace.root))
            for p in self.trace.root.rglob("*")
            if p.is_file() and p.suffix in (".sqlite", ".csv", ".nsys-rep")
        ]
        return dict(self.status(), database=file, artifacts=sorted(artifacts))

    async def command(self, command):
        require(command in ("start", "stop", "dump"), "Unknown command")
        async with self.lock:
            op = {"start": self.start, "stop": self.stop, "dump": self.dump}[command]
            task = asyncio.create_task(asyncio.to_thread(op))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                await task
                raise

    def close(self):
        if self.window is not None:
            self.stop()
