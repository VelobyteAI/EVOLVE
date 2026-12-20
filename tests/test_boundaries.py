import asyncio
import unittest

from verified_serving.library import PIPELINE, Catalog, Invalid
from verified_serving.library.tuning import candidates
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Fleet, capabilities, default_plan


class ActiveMove(unittest.IsolatedAsyncioTestCase):
    async def test_move_again_during_decode(self):
        class SlowDecode(Reference):
            def __init__(self):
                super().__init__(drafter="suffix")
                self.started = asyncio.Event()
                self.continue_ = asyncio.Event()

            async def step(self, rows):
                outputs = await super().step(rows)
                if not rows[0].prompt:
                    self.started.set()
                    await self.continue_.wait()
                return outputs

        catalog = Catalog.bundled()
        async with Fleet(catalog, [Reference()]) as oracle:
            expected = await oracle.generate([3, 4, 3, 4], limit=16)
        source, dest = Reference(), SlowDecode()
        pool = [source, dest]
        plan = default_plan(catalog, migrate=True, context=capabilities(pool))
        async with Fleet(catalog, pool, plan) as fleet:
            stream = fleet.submit([3, 4, 3, 4], limit=16)
            await asyncio.wait_for(dest.started.wait(), 5)
            self.assertFalse(source.live)
            fleet.request_move(stream.id, 0)
            with self.assertRaises(Invalid):
                fleet.request_move(stream.id, 0)
            dest.continue_.set()
            self.assertEqual(tuple([token async for token in stream]), expected)
            self.assertEqual(fleet.metrics["transfers"], 2)
            self.assertEqual([worker.load for worker in fleet.instances], [0, 0])
        self.assertFalse(source.live or dest.live)


class SearchScope(unittest.TestCase):
    def test_whole_plan_locks(self):
        catalog = Catalog.bundled()
        context = {"cpu", "portable", "fleet"}
        plan = default_plan(catalog, context=context)
        solutions = list(
            candidates(
                catalog.search(), plan, context=context, limit=12, locks=[(1, "tokens"), (3, "quantum")]
            )
        )
        self.assertEqual(solutions[0].calls, plan.calls)
        self.assertEqual(solutions[0].id, plan.restrict([(1, "tokens"), (3, "quantum")]).id)
        self.assertNotEqual(solutions[0].id, plan.id)
        self.assertTrue(
            all(p.calls[1][1]["tokens"] == 2048 and p.calls[3][1]["quantum"] == 4 for p in solutions)
        )
        with self.assertRaises(Invalid):
            list(candidates(catalog.search(), plan, context=context, limit=8, locks=[(1, "fake")]))

    def test_every_parameter_default_is_concrete(self):
        catalog = Catalog.bundled()
        for result in catalog.search().paths(PIPELINE, context={"fleet", "portable"}):
            for selection in result.choices:
                self.assertEqual(selection.parameters, catalog.family(selection.entry).domain.bind())
