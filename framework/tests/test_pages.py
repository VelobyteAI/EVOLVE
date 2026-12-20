import asyncio
import unittest

from evolve.library import Catalog, Invalid
from evolve.providers.pages import Pages
from evolve.providers.reference import Reference
from evolve.providers.space import configured
from evolve.runtime.capacity import Capacity
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.request import Busy


class StateCapacity(unittest.IsolatedAsyncioTestCase):
    def test_pages_share_only_complete_predecessors(self):
        pool = Pages(5, 4)
        first, writes, prior = pool.reserve(None, 6)
        self.assertIsNone(prior)
        self.assertEqual(len(writes), 2)
        second, other, tail = pool.reserve(first, 3)
        self.assertNotIn(tail, other)
        self.assertEqual(tail, first.ids[1])
        self.assertEqual(second.ids[0], first.ids[0])
        self.assertNotEqual(pool.slot(second, 4), pool.slot(first, 4))
        with self.assertRaises(Invalid):
            pool.reserve(second, 7)
        self.assertEqual(len(pool.available), 1)
        pool.release(first)
        self.assertNotIn(second.ids[0], pool.available)
        again, _, _ = pool.reserve(None, 1)
        self.assertEqual(again.ids[0], tail)
        with self.assertRaises(Invalid):
            pool.release(first)
        with self.assertRaises(Invalid):
            pool.slot(first, 4)
        pool.release(second)
        pool.release(again)
        self.assertEqual(set(pool.available), set(range(5)))
        self.assertFalse(pool.live or pool.refs)

    def test_indexed_conditional_page_controls(self):
        source = configured("local/model", context=8192, devices=("cpu", "cuda"))
        catalog = source.catalog()
        point = dict(device="cuda", cache="paged", page_count=1024, page_tokens=16)
        choice = catalog.search().choice(source.name, point)
        self.assertEqual(choice.parameters["graph_entries"], 0)
        catalog.search().choice(source.name, dict(point, graph_entries=8))
        for bad in (
            dict(point, device="cpu"),
            dict(point, page_count=512),
            dict(point, page_tokens=0),
            dict(point, cache="packed"),
        ):
            with self.assertRaises(Invalid):
                catalog.search().choice(source.name, bad)

    async def test_refuse_instead_of_overcommit_and_return_capacity(self):
        catalog = Catalog.bundled()
        workers = [Reference(), Reference()]
        for p in workers:
            p.state_capacity = (Capacity(5, 8, 1),)
        plan = default_plan(catalog, migrate=True, context=capabilities(workers))
        async with Fleet(catalog, workers, plan) as fleet:
            row = fleet.submit([3] * 18, limit=12)
            with self.assertRaises(Busy):
                fleet.submit([1], limit=12)
            row.cancel()
            self.assertEqual([x async for x in row], [])
            await asyncio.sleep(0)
            self.assertEqual(len(await fleet.generate([2], limit=12)), 12)
        self.assertEqual(fleet.ledger.left, [[5], [5]])
        self.assertFalse(any(p.live for p in workers))
