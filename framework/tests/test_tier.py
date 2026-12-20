import asyncio
import tempfile
import unittest
from pathlib import Path

from evolve.library import Catalog, Invalid
from evolve.providers.reference import Reference
from evolve.providers.space import configured
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.fleet import Fleet
from evolve.runtime.tier import Tier


class Memory(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.target = Reference()
        self.worker = Tier(self.target, self.path, resident_states=1, spill_mib=1)

    async def test_budget_and_reclamation(self):
        catalog = Catalog.bundled()
        async with Fleet(catalog, [self.worker]) as fleet, Fleet(catalog, [Reference()]) as base:
            prompts = [[index] * 17 for index in range(7)]
            expected = [await base.generate(row, limit=4) for row in prompts]
            actual = await asyncio.gather(*(fleet.generate(row, limit=4) for row in prompts))
            self.assertEqual(actual, expected)
        self.assertTrue(self.worker.stats["evictions"])
        self.assertGreater(self.worker.stats["read_bytes"], 0)
        self.assertEqual(self.worker.used, 0)
        self.assertFalse(self.target.live or self.worker.live or list(self.path.iterdir()))

    async def test_partial_page_and_stale_handle(self):
        worker = self.worker
        rows = [Invocation(Ticket(i, 0, 0, 0), None, (i, 2, 7), 0, frozenset()) for i in (1, 2)]
        first, second = await worker.step(rows)
        self.assertTrue(first.state.page)
        first.state.page.stream.truncate(2)
        with self.assertRaisesRegex(Invalid, "Corrupt"):
            await worker.export(first.state)
        worker.release(first.state)
        worker.release(second.state)
        (fresh,) = await worker.step(rows[:1])
        with self.assertRaises(Invalid):
            await worker.export(first.state)
        worker.release(fresh.state)
        await worker.release_barrier()

    async def test_pressure_is_explicit(self):
        self.worker.limit = 2
        rows = [Invocation(Ticket(i, 0, 0, 0), None, (i, 2, 7), 0, frozenset()) for i in (1, 2)]
        with self.assertRaisesRegex(Invalid, "exhausted"):
            await self.worker.step(rows)
        await self.worker.release_barrier()
        self.assertFalse(self.target.live)

    async def test_cancellation_during_eviction(self):
        started, resume = asyncio.Event(), asyncio.Event()

        class Wait(Reference):
            async def export(self, state):
                started.set()
                await resume.wait()
                return await super().export(state)

        worker = Tier(Wait(), self.path, resident_states=0, spill_mib=1)
        async with Fleet(Catalog.bundled(), [worker]) as fleet:
            stream = fleet.submit([1, 3], limit=2)
            await asyncio.wait_for(started.wait(), 3)
            stream.cancel()
            resume.set()
            await asyncio.wait_for(fleet.drain(), 3)
            self.assertFalse(worker.used or worker.live or worker.inner.live)
            self.assertEqual([x async for x in stream], [])

    def test_memory_binding_is_searchable(self):
        program = configured("reference", memory_directory=self.path)
        catalog = program.catalog()
        choice = catalog.search().choice("reference", {"spill_mib": 3, "resident_states": 4})
        worker = program.realize(catalog, choice)
        self.assertEqual(worker.keep, 4)
        self.assertEqual(worker.limit, 3 << 20)
        self.assertNotIn(str(self.path), str(worker.installation()))
