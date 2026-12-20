import asyncio
import os
import stat
import tempfile
from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

from ..library.data import digest, integer, require
from ..observation import probes
from .binding import step
from .capacity import limits
from .ownership import Ownership


@dataclass(frozen=True, slots=True)
class Page:
    stream: object
    length: int
    checksum: str


@dataclass(eq=False, slots=True)
class Cell:
    value: object
    position: int
    page: Page | None = None


def _store(directory, data):
    file = tempfile.TemporaryFile(dir=directory, buffering=0)
    try:
        require(file.write(data) == len(data), "Short state write")
        return Page(file, len(data), digest(data))
    except BaseException:
        file.close()
        raise


def _fetch(page):
    with os.fdopen(os.dup(page.stream.fileno()), "rb") as stream:
        data = os.pread(stream.fileno(), page.length, 0)
        require(len(data) == page.length and digest(data) == page.checksum, "Corrupt state page")
        return data


class Tier:
    def __init__(self, provider, directory, *, resident_states, spill_mib):
        folder = Path(directory)
        require(not folder.is_symlink() and folder.is_dir(), "Supply a private memory directory")
        info = folder.stat()
        require(
            info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "Memory directory must be owned and mode 0700",
        )
        self.folder = folder.resolve()
        self.inner = provider
        self.apply = step(provider)
        self.state_capacity = limits(provider)
        self.contract = provider.contract
        require(self.contract.wire_id, "Backing state requires an exportable callable")
        self.device = provider.device
        self.limit = integer(spill_mib, minimum=1, maximum=1048576) << 20
        self.keep = integer(resident_states, minimum=0, maximum=65536)
        self.resident = OrderedDict()
        self.live = set()
        self.used = 0
        self.stats = Counter()
        self.owner = Ownership(provider, self.fail)
        self.fault = None
        self.lock = asyncio.Lock()
        self.writing = None
        self.retiring = False

    def fail(self, error):
        self.fault = error

    @property
    def closed(self):
        return bool(self.fault) or getattr(self.inner, "closed", False)

    def _add(self, value, offset):
        cell = Cell(value, offset)
        self.live.add(cell)
        self.resident[cell] = None
        return cell

    async def _balance(self):
        while len(self.resident) > self.keep:
            cell = next(iter(self.resident))
            self.writing = cell
            try:
                payload = await self.inner.export(cell.value)
                require(
                    type(payload) is bytes and 0 < len(payload) <= self.contract.max_transfer_bytes,
                    "Invalid state export",
                )
                require(len(payload) <= self.limit - self.used, "State backing store exhausted")
                begin = probes.now()
                page = await asyncio.to_thread(_store, self.folder, payload)
                probes.mark(6, begin, value=len(payload))
            finally:
                self.writing = None
                if self.retiring:
                    self.retiring = False
                    self.release(cell)
            if cell not in self.live:
                page.stream.close()
                continue
            del self.resident[cell]
            self.used += page.length
            cell.page = page
            old, cell.value = cell.value, None
            self.owner.release(old)
            require(not self.closed, "Provider release failed")
            self.stats["evictions"] += 1
            self.stats["written_bytes"] += page.length

    async def _read(self, cell):
        require(cell in self.live and cell.page is not None, "Unknown state page")
        begin = probes.now()
        raw = await asyncio.to_thread(_fetch, cell.page)
        probes.mark(7, begin, value=len(raw))
        self.stats["read_bytes"] += len(raw)
        return raw

    async def _borrow(self, row, temporary):
        cell = row.state
        if cell is None:
            require(row.ticket.offset == 0 and row.prompt, "State required")
            return row
        require(cell in self.live and row.ticket.offset == cell.position, "Stale state")
        if cell.page is None:
            self.resident.move_to_end(cell)
            return replace(row, state=cell.value)
        raw = await self._read(cell)
        value = self.owner.acquire(await self.inner.restore(raw, cell.position))
        temporary.append(value)
        return replace(row, state=value)

    async def step(self, rows):
        async with self.lock:
            require(not self.closed and 0 < len(rows) <= self.contract.capacity, "Cannot run batch")
            borrowed = [row.state for row in rows if row.state is not None]
            require(len(borrowed) == len(set(borrowed)), "Duplicate state")
            temporary = []
            allocated = []
            try:
                calls = tuple([await self._borrow(row, temporary) for row in rows])
                results = await self.apply(calls)
                deltas = self.owner.accept(calls, results)
                for result, delta in zip(results, deltas, strict=True):
                    allocated.append(self._add(result.state, result.ticket.offset + delta))
                for raw in temporary:
                    self.owner.release(raw)
                temporary.clear()
                await self._balance()
                require(not self.closed, "Provider unavailable")
                return tuple(replace(r, state=cell) for r, cell in zip(results, allocated, strict=True))
            except BaseException:
                for cell in allocated:
                    self.release(cell)
                raise
            finally:
                for raw in temporary:
                    self.owner.release(raw)

    async def restore(self, payload, offset):
        async with self.lock:
            integer(offset, minimum=1, maximum=self.contract.context)
            require(
                not self.closed
                and type(payload) is bytes
                and 0 < len(payload) <= self.contract.max_transfer_bytes,
                "Invalid state restoration",
            )
            raw = self.owner.acquire(await self.inner.restore(payload, offset))
            cell = self._add(raw, offset)
            try:
                await self._balance()
                return cell
            except BaseException:
                self.release(cell)
                raise

    async def export(self, cell):
        async with self.lock:
            require(not self.closed and cell in self.live, "Unknown state handle")
            if cell.page is not None:
                return await self._read(cell)
            return await self.inner.export(cell.value)

    def release(self, cell):
        if cell is self.writing:
            require(not self.retiring, "Already releasing page")
            self.retiring = True
            return
        self.live.remove(cell)
        if cell.page is None:
            del self.resident[cell]
            self.owner.release(cell.value)
            cell.value = None
            require(not self.fault, "Failed to release resident state")
        else:
            self.used -= cell.page.length
            cell.page.stream.close()

    async def release_barrier(self):
        require(
            not self.live and not self.used and not self.owner.held and not self.fault,
            "Busy or failed memory tier",
        )
        if barrier := getattr(self.inner, "release_barrier", None):
            await barrier()

    def installation(self):
        return dict(
            provider="region.tier.v1",
            residency=self.keep,
            capacity=self.limit,
            inner=self.inner.installation(),
            component=self.apply.id,
        )
