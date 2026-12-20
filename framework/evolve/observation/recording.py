import json
import logging
import os
import sqlite3
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from time import monotonic, sleep, time_ns
from uuid import uuid4

from ..library.data import integer, require
from . import probes, queries


class Recorder:
    def __init__(self, directory, limit_mib=64):
        self.root = Path(directory) / f"{time_ns()}-{uuid4().hex}"
        self.limit = integer(limit_mib, minimum=1, maximum=16384) * 2**20
        self.before = {}
        self.bindings = {}
        self.executions = {}

    def __enter__(self):
        try:
            import _evolve_probe
        except ModuleNotFoundError as error:
            if error.name != "_evolve_probe":
                raise
            raise ValueError(
                "EVOLVE needs the native recorder. Install with python3 -m pip install . "
                "or run make recorder and set PYTHONPATH=framework:build/recorder"
            ) from error

        self.native = _evolve_probe
        self.closed = False
        self.root.mkdir(mode=0o700, parents=True)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self.native.start(fd, self.limit)
        finally:
            os.close(fd)
        self.before = self.native.status()
        probes.active = True
        try:
            self.write()
        except BaseException:
            probes.active = False
            self.native.stop()
            raise
        return self

    def plans(self, plans):
        for key in plans:
            code = int(key[7:22], 16)
            require(
                code not in self.bindings or self.bindings[code] == key,
                "Trace reference collision",
            )
            self.bindings[code] = key
        self.write()

    def trial(self, plan, execution, cycle, begin, elapsed):
        code = int(execution[7:22], 16)
        require(self.executions.setdefault(code, execution) == execution, "Execution identity collision")
        probes.emit(14, begin, begin + elapsed, 0, 0, 0, cycle, code, int(plan[7:22], 16))

    def status(self):
        status = self.native.status()
        for key in ("written", "flushed"):
            status[key] -= self.before["written"]
        return status

    def write(self):
        meta = dict(
            schema=1,
            clock="monotonic",
            counters=self.status(),
            kinds=probes.KINDS,
            custom=probes.probes.schema(),
            reasons=probes.REASONS,
            plans=self.bindings,
            executions=self.executions,
        )
        temp = self.root / "summary.part"
        temp.write_text(json.dumps(meta, sort_keys=True))
        temp.replace(self.root / "summary.json")

    def dump(self):
        target = self.native.status()["written"]
        end = monotonic() + 3
        while self.native.status()["flushed"] < target:
            require(monotonic() < end, "Recorder has not drained yet")
            sleep(0.003)
        self.write()
        path = self.root / "events.sqlite"
        with closing(sqlite3.connect(path)) as connection:
            with connection:
                for name in ("steps", "requests", "router", "probes"):
                    self._snapshot(connection, name)
                queries.install(connection)
                connection.execute("CREATE TABLE IF NOT EXISTS metadata(doc TEXT)")
                connection.execute("DELETE FROM metadata")
                connection.execute(
                    "INSERT INTO metadata VALUES(?)", ((self.root / "summary.json").read_text(),)
                )
        return path.name

    def _snapshot(self, connection, name):
        connection.execute(f"CREATE TABLE IF NOT EXISTS {name}(event TEXT NOT NULL)")
        connection.execute(f"DELETE FROM {name}")
        with closing_streams(self.root, name) as streams:
            for stream, size in streams:
                while stream.tell() < size:
                    block = stream.readlines(min(size - stream.tell(), 2**18))
                    if not block:
                        break
                    connection.executemany(
                        f"INSERT INTO {name} VALUES(?)", ((v.decode(),) for v in block if v.endswith(b"\n"))
                    )

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        probes.active = False
        status = self.native.stop()
        if status["dropped"] or status["errors"]:
            logging.warning("EVOLVE local observation loss %s", self.status())
        self.write()


@contextmanager
def closing_streams(root, name):
    current = root / (name + ".jsonl")
    previous = root / (name + ".jsonl.previous")
    for _ in range(4):
        with ExitStack() as stack:
            try:
                new = stack.enter_context(current.open("rb"))
                files = [new]
                if previous.is_file():
                    files.insert(0, stack.enter_context(previous.open("rb")))
                if not os.path.samestat(os.fstat(new.fileno()), current.stat()):
                    continue
                streams = [(file, os.fstat(file.fileno()).st_size) for file in files]
            except FileNotFoundError:
                continue
            yield streams
            return
    raise RuntimeError("Trace files rotating too quickly to snapshot")
