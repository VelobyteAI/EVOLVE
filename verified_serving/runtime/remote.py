"""Adapt a trusted byte stream to the same step contract as an in-process callable."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass

from ..library.data import integer, require
from .contract import Contract, Outcome, State, Ticket
from .request import ServingError
from .transfer import Transfer
from .wire import PROTOCOL, frame, size


@dataclass(frozen=True, slots=True, eq=False)
class Handle:
    key: int


class Remote:
    """One serialized command stream per worker, independent of other workers.

    Endpoints supplied from outside this process must be authenticated and
    confidential. Any timeout poisons the connection. Do not reissue a partial
    request on another worker without retaining the authoritative prefix.
    """

    def __init__(self, reader, writer, *, timeout=60):
        self.reader = reader
        self.writer = writer
        self.timeout = timeout
        self.lock = asyncio.Lock()
        self.live = {}
        self.pending = []
        self.closed = False

    @classmethod
    async def attach(cls, reader, writer, *, timeout=60):
        instance = cls(reader, writer, timeout=timeout)
        header = await instance.exchange("hello")
        require(header["protocol"] == PROTOCOL, "Worker protocol mismatch")
        info = header["contract"]
        info["states"] = tuple(State(**s) for s in info["states"])
        instance.contract = Contract(**info)
        instance.device = header["device"]
        instance.binding = header["binding"]
        instance.runtime = header["runtime"]
        return instance

    def installation(self):
        require(self.binding is not None, "Worker cannot be pinned")
        return {"transport": PROTOCOL, "runtime": self.runtime, "worker": self.binding}

    async def exchange(self, operation, payload=None, **fields):
        async with self.lock:
            require(not self.closed, "Worker stream closed")
            try:
                async with asyncio.timeout(self.timeout):
                    if payload is not None:
                        fields["bytes"] = integer(
                            len(payload),
                            minimum=1,
                            maximum=Transfer.limit(self.contract, fields["packet"]["codec"])
                            if operation == "restore_packet"
                            else self.contract.max_transfer_bytes,
                        )
                    self.writer.write(frame(dict(op=operation, **fields)))
                    if payload is not None:
                        view = memoryview(payload)
                        for i in range(0, len(view), 256 * 1024):
                            self.writer.write(view[i : i + 256 * 1024])
                            await self.writer.drain()
                    await self.writer.drain()
                    header = await self.reader.readexactly(4)
                    data = await self.reader.readexactly(size(header))
                    result = json.loads(data)
                    if "error" in result:
                        raise ServingError(result["error"])
                    if operation == "export_packet":
                        metadata = result["value"]
                        length = integer(
                            metadata["bytes"],
                            minimum=1,
                            maximum=Transfer.limit(self.contract, fields["codec"]),
                        )
                        return Transfer.read(metadata, await self.reader.readexactly(length))
                    if operation == "export":
                        length = integer(
                            result["value"], minimum=1, maximum=self.contract.max_transfer_bytes
                        )
                        return await self.reader.readexactly(length)
                    return result["value"]
            except BaseException:
                self.closed = True
                self.writer.close()
                raise
            finally:
                # Release messages cannot interleave with a partial binary payload.
                for key in self.pending:
                    self._drop(key)
                self.pending.clear()

    def _own(self, key):
        integer(key, minimum=1)
        require(key not in self.live, "Remote handle already borrowed")
        self.live[key] = Handle(key)
        return self.live[key]

    def _key(self, state):
        require(self.live.get(state.key) is state, "Wrong worker state handle")
        return state.key

    async def step(self, rows):
        encoded = [
            dict(
                ticket=asdict(row.ticket),
                state=self._key(row.state) if row.state is not None else 0,
                prompt=row.prompt,
                grant=row.grant,
                stop=sorted(row.stop),
            )
            for row in rows
        ]
        response = await self.exchange("step", rows=encoded)
        # Publish handles only once the entire reply is known to be valid.
        # The worker owns cleanup after any incomplete exchange.
        try:
            require(type(response) is list and len(response) == len(rows), "Worker batch mismatch")
            staged = {}
            results = []
            for row, raw in zip(rows, response, strict=True):
                key = integer(raw["state"], minimum=1)
                require(key not in staged and key not in self.live, "Duplicate worker handle")
                staged[key] = Handle(key)
                outcome = Outcome(Ticket(**raw["ticket"]), staged[key], tuple(raw["tokens"]))
                outcome.check(self.contract, row)
                results.append(outcome)
            self.live.update(staged)
            return tuple(results)
        except BaseException:
            self.closed = True
            self.writer.close()
            raise

    async def export_packet(self, state, ticket, codec):
        return await self.exchange(
            "export_packet", state=self._key(state), ticket=asdict(ticket), codec=codec
        )

    async def restore_packet(self, packet, ticket):
        key = await self.exchange(
            "restore_packet", payload=packet.payload, packet=packet.header(), ticket=asdict(ticket)
        )
        return self._own(key)

    async def export(self, state):
        return await self.exchange("export", state=self._key(state))

    async def restore(self, payload, offset):
        key = await self.exchange("restore", payload=payload, offset=offset)
        return self._own(key)

    def release(self, state):
        key = self._key(state)
        del self.live[key]
        if self.lock.locked():
            self.pending.append(key)
        else:
            self._drop(key)

    def _drop(self, key):
        if not self.closed:
            try:
                self.writer.write(frame(dict(op="release", state=key)))
            except (ConnectionError, OSError):
                self.closed = True
                self.writer.close()

    async def barrier(self):
        count = await self.exchange("barrier")
        require(count == len(self.live), "Worker disagrees about outstanding states")
        return count

    async def release_barrier(self):
        """Called at fleet drain after the last release message has been queued."""
        require(await self.barrier() == 0, "Remote state still live")

    async def close(self):
        if not self.closed:
            try:
                await self.exchange("close")
            finally:
                self.closed = True
                self.writer.close()


@asynccontextmanager
async def process(*args, timeout=120):
    """Use an isolated worker process. Program selection remains operator-owned."""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "verified_serving.worker",
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        client = await Remote.attach(child.stdout, child.stdin, timeout=timeout)
        try:
            yield client
        finally:
            await client.close()
    finally:
        child.stdin.close()
        try:
            await asyncio.wait_for(child.wait(), 5)
        except TimeoutError:
            child.kill()
            await child.wait()
