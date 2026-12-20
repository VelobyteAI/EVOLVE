"""Explicit training handoff across a drained set of co-located instances."""

import asyncio
from dataclasses import dataclass, replace

from ..library.data import integer, require


@dataclass(frozen=True, slots=True)
class Memory:
    """Physical availability, allocator reservations, and live bytes on one device."""

    available: int
    reserved: int
    allocated: int

    def yielded(self, after):
        return max(
            0,
            min(
                after.available - self.available,
                self.reserved - after.reserved,
                self.allocated - after.allocated,
            ),
        )


@dataclass(frozen=True, slots=True)
class Release:
    minimum: int
    before: Memory
    after: Memory

    @property
    def observed(self):
        return self.before.yielded(self.after)


class Handoff:
    """Phase changes are exclusive. A partial provider operation is terminal.

    On failure, do not publish availability or allow the old installation to
    submit more work. Rebuild the fleet from a known-good installation.
    """

    def __init__(self, fleet, allocator):
        require(not fleet.closed and not fleet.paused and fleet.training is None, "Fleet already busy")
        self.fleet = fleet
        self.allocator = allocator
        self.providers = [w.provider for w in fleet.instances]
        self.phase = "serving"
        self._lock = asyncio.Lock()
        self.version = fleet.contract.version
        self.original = tuple(p.contract for p in self.providers)
        self.releases = {}
        self.mode = None
        fleet.training = self

    async def sleep(self, minimum, *, mode="offload"):
        """Return only after a positive measured handoff at every target device."""
        async with self._lock:
            integer(minimum, minimum=1)
            require(mode in ("offload", "discard"), "Invalid sleep level")
            require(self.phase == "serving" and not self.fleet.closed, "Cannot enter sleep")
            self.phase = "draining"
            self.mode = mode
            self.releases = {}
            try:
                await self.fleet.drain()
                require(all(not w.load and not w.queue for w in self.fleet.instances), "Undrained instance")
                before = self.allocator.measure(self.providers)
                require(bool(before), "No device measurements")
                self.allocator.release(self.providers, mode)
                after = self.allocator.measure(self.providers)
                require(before.keys() == after.keys(), "Device set changed")
                self.releases = {d: Release(minimum, start, after[d]) for d, start in before.items()}
                require(
                    all(r.observed >= minimum for r in self.releases.values()),
                    "Insufficient measured release for training",
                )
                if self.fleet.controller:
                    records = tuple(self.fleet._requests.values())
                    outstanding = sum(r.outstanding is not None for r in records)
                    transfers = sum(r.moving for r in records)
                    await self.fleet.controller.check(
                        [
                            (
                                (
                                    5,
                                    int(self.fleet.paused),
                                    len(records),
                                    outstanding,
                                    transfers,
                                    r.minimum,
                                    r.observed,
                                ),
                                1,
                            )
                            for r in self.releases.values()
                        ]
                    )
                self.phase = "sleeping"
                return dict(self.releases)
            except BaseException:
                self.phase = "failed"
                raise

    async def reserve_weights(self):
        async with self._lock:
            require(self.phase == "sleeping" and not self.fleet.closed, "Expected sleeping fleet")
            self.phase = "failed"
            self.allocator.reserve(self.providers, self.mode)
            self.phase = "allocated" if self.mode == "discard" else "weights"

    async def update_weights(self, weights):
        async with self._lock:
            require(self.phase == "allocated" and not self.fleet.closed, "Weight update not authorized")
            self.phase = "failed"
            self.allocator.install(self.providers, weights)
            current = self.providers[0].contract
            require(self.version != current.version, "Weight generation did not advance")
            self._validate(current.version)
            self.version = current.version
            self.phase = "weights"

    def _validate(self, version):
        require(
            all(
                p.contract == replace(original, version=version)
                for p, original in zip(self.providers, self.original, strict=True)
            ),
            "Divergent weight generation or provider contract changed",
        )

    async def wake(self):
        async with self._lock:
            require(self.phase == "weights" and not self.fleet.closed, "Weights not committed")
            self.phase = "failed"
            self.allocator.rebind(self.providers)
            contract = self.providers[0].contract
            self._validate(self.version)
            if self.fleet.controller:
                await self.fleet.controller.restored(
                    self.version, [p.contract.version for p in self.providers]
                )
            require(not self.fleet.closed, "Fleet closed during rebind")
            self.fleet.contract = contract
            self.phase = "serving"
            self.fleet.paused = False
