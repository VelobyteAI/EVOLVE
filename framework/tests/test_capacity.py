import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

from evolve.library import Catalog
from evolve.providers.reference import Reference
from evolve.runtime.capacity import Capacity
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.programs import Programs
from evolve.runtime.request import Busy
from evolve.runtime.trials import replace_region

from tests.test_policies import choice


def worker(capacity=5):
    model = Reference(capacity=2)
    model.state_capacity = (Capacity(capacity, 8, 1), Capacity(30, 1, 0))
    return model


async def read(row):
    async with row:
        return tuple([x async for x in row])


class PoolPlacement(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        base = Catalog.bundled()
        cls.catalog = base.extend([choice(base)])

    def build(self, workers, *, migrate=False, route=None):
        context = capabilities(workers)
        plan = default_plan(self.catalog, migrate=migrate, context=context)
        controller = None
        if route:
            plan = replace_region(self.catalog.search(), plan, "placement.cooperative", {}, context)
            controller = Mock(spec=Programs)
            controller.policy = None
            controller.ready = True
            controller.choose = route
            controller.apply = AsyncMock(side_effect=lambda batch, rows: rows)
        return Fleet(self.catalog, workers, plan, controller=controller)

    async def test_program_uses_full_pool(self):
        counts = []

        async def choose(args, count, pressure, position):
            counts.append(count)
            return 1

        workers = [worker() for _ in range(6)]
        async with self.build(workers, route=choose) as fleet:
            rows = [fleet.submit([i] * 21, limit=9) for i in range(6)]
            self.assertEqual(fleet.ledger.left, [[0, 0]] * 6)
            with self.assertRaises(Busy):
                fleet.submit([7], limit=1)
            answers = await asyncio.gather(*(read(row) for row in rows))
            self.assertTrue(all(len(row) == 9 for row in answers))
            self.assertEqual(counts, [1] * 6)
        self.assertEqual(fleet.ledger.left, [[5, 30]] * 6)

    async def test_reselect_when_target_fills_during_decision(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        choices = []

        async def choose(args, count, pressure, position):
            if position == 21:
                choices.append(count)
                if len(choices) == 1:
                    entered.set()
                    await release.wait()
                    return 2
            return 1

        workers = [worker() for _ in range(2)]
        async with self.build(workers, route=choose) as fleet:
            first = fleet.submit([3] * 21, limit=9)
            await asyncio.wait_for(entered.wait(), 2)
            second = fleet.submit([4] * 20, limit=10)
            release.set()
            answers = await asyncio.gather(read(first), read(second))
            self.assertEqual([len(v) for v in answers], [9, 10])
            self.assertEqual(choices, [2, 1])
            self.assertEqual([w.prompt_rows for w in fleet.instances], [1, 1])
        self.assertEqual(fleet.ledger.left, [[5, 30]] * 2)

    async def test_atomic_explicit_destination_under_pressure(self):
        workers = [worker() for _ in range(5)]
        async with self.build(workers, migrate=True) as fleet:
            first = fleet.submit([3] * 21, limit=9)
            second = fleet.submit([4] * 21, limit=9)
            self.assertEqual(fleet.ledger.left, [[0, 0]] * 4 + [[5, 30]])
            with self.assertRaises(Busy):
                fleet.submit([7] * 21, limit=9)
            self.assertEqual(fleet.ledger.left, [[0, 0]] * 4 + [[5, 30]])
            with self.assertRaises(Busy):
                fleet.request_move(first.id, 2)
            self.assertIsNone(fleet._requests[first.id].next_owner)
            fleet.request_move(first.id, 4)
            self.assertEqual(fleet.ledger.left, [[0, 0], [5, 30], [0, 0], [0, 0], [0, 0]])
            answers = await asyncio.gather(read(first), read(second))
            self.assertEqual([len(v) for v in answers], [9, 9])
            self.assertEqual(fleet.metrics["transfers"], 2)
        self.assertFalse(any(w.live for w in workers))
        self.assertEqual(fleet.ledger.left, [[5, 30]] * 5)

    async def test_cancelled_program_drops_held_slots(self):
        entered = asyncio.Event()
        release = asyncio.Event()

        async def choose(args, count, pressure, position):
            entered.set()
            await release.wait()
            return count

        workers = [worker(2), worker(), worker(), worker()]
        async with self.build(workers, migrate=True, route=choose) as fleet:
            row = fleet.submit([1] * 21, limit=9)
            await asyncio.wait_for(entered.wait(), 2)
            row.cancel()
            release.set()
            self.assertEqual(await read(row), ())
        self.assertEqual(fleet.ledger.left, [[2, 30]] + [[5, 30]] * 3)
        self.assertEqual(fleet.metrics["retired"], 1)
        self.assertFalse(any(w.live for w in workers))
