import asyncio
import tempfile
import unittest
from dataclasses import replace

from evolve.library import Catalog, Invalid
from evolve.providers.reference import Reference
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.fleet import Fleet, capabilities, default_plan
from evolve.runtime.group import Group
from evolve.runtime.installation import pin, reopen
from evolve.runtime.request import ServingError


class GroupTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = Catalog.bundled()

    def migrating(self, members):
        plan = default_plan(self.catalog, context=capabilities(members), migrate=True)
        return Group(self.catalog, members, plan)

    async def test_independent_nested_plans_and_restore(self):
        children = [Reference(capacity=1), Reference(capacity=2, drafter="ngram")]
        inner = self.migrating(children)
        outer = Group(self.catalog, [inner])
        fleet = Fleet(self.catalog, [outer])
        with tempfile.TemporaryDirectory() as directory:
            key = pin(directory, self.catalog, fleet.plan, [outer])
            async with reopen(directory, key, [outer]) as active:
                async with Fleet(self.catalog, [Reference()]) as single:
                    prompts = [[n] * 550 for n in range(1, 5)]
                    target = [await single.generate(p, limit=7) for p in prompts]
                    batch = await asyncio.gather(*(active.generate(p, limit=7) for p in prompts))
                    self.assertEqual(batch, target)
            self.assertEqual(inner.stats["transfers"], 4)
            self.assertFalse(outer.live or inner.live or any(child.live for child in children))
            with self.assertRaises(Invalid):
                reopen(directory, key, [Group(self.catalog, children)])

    async def test_ownership_is_linear(self):
        provider = Reference()
        layer = Group(self.catalog, [provider])
        with self.assertRaises(Invalid):
            Fleet(self.catalog, [provider, layer])
        with self.assertRaises(Invalid):
            Group(self.catalog, [layer, layer])
        start = Invocation(Ticket(1, 0, 0, 0), None, (4, 5), 0, frozenset())
        (first,) = await layer.step([start])
        row = Invocation(Ticket(1, 0, 0, 2), first.state, (), 2, frozenset())
        for borrowed in ((row, row), (replace(row, ticket=Ticket(2, 0, 0, 2)),)):
            with self.assertRaises(Invalid):
                await layer.step(borrowed)
        layer.release(first.state)
        with self.assertRaises(Invalid):
            await layer.step([row])
        await layer.release_barrier()

    async def test_parent_can_relocate_group_state(self):
        workers = [Group(self.catalog, [Reference(), Reference()]), Reference()]
        plan = default_plan(self.catalog, context=capabilities(workers), migrate=True)
        async with Fleet(self.catalog, workers, plan) as fleet:
            for _ in range(3):
                self.assertEqual(len(await fleet.generate([5, 6], limit=17)), 17)
            self.assertEqual(fleet.metrics["transfers"], 3)

    async def test_release_other_branches_when_a_child_fails(self):
        class Broken(Reference):
            async def step(self, rows):
                await asyncio.sleep(0)
                raise RuntimeError("unavailable")

        good = Reference()
        group = Group(self.catalog, [good, Broken()])
        async with Fleet(self.catalog, [group]) as fleet:
            rows = await asyncio.gather(
                *(fleet.generate([i], limit=5) for i in range(2)), return_exceptions=True
            )
            self.assertTrue(all(isinstance(e, ServingError) for e in rows))
        self.assertFalse(good.live or group.live)
