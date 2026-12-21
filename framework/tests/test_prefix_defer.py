import asyncio
import unittest

from evolve.library import Catalog
from evolve.library.index import Binder
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities


class GatedReference(Reference):
    def __init__(self):
        super().__init__()
        self.entered = asyncio.Event()
        self.release_gate = asyncio.Event()
        self.gate_first = True
        self.fail_first = False

    async def step(self, rows):
        if self.gate_first:
            self.gate_first = False
            self.entered.set()
            await self.release_gate.wait()
            if self.fail_first:
                raise RuntimeError("leader failed")
        return await super().step(rows)


class PrefixDeferral(unittest.TestCase):
    def _plan(self, catalog, provider):
        ctx = capabilities([provider], private=True)
        binder = Binder(catalog)
        return binder.compose(
            catalog.basis.entry,
            [
                binder.choice("prefix.placement"),
                binder.choice("prefill.reuse", {"kib": 1024, "minimum": 4, "tokens": 64, "mode": "fused"}),
                binder.choice("local"),
                binder.choice("generation"),
            ],
            context=ctx,
        )

    def test_defer_shared_prefix_matches_baseline_outputs(self):
        asyncio.run(self._exercise_defer())

    async def _exercise_defer(self):
        catalog = Catalog.bundled()
        shared = tuple((i % 17) + 1 for i in range(32))
        prompts = [shared + (20 + r, 21 + r, 22 + r, 23 + r) for r in range(4)]

        off_provider = Reference()
        plan = self._plan(catalog, off_provider)
        async with Fleet(catalog, [off_provider], plan=plan, max_requests=16, private=True) as baseline:
            baseline.prefix.defer = False
            expected = await asyncio.gather(*(baseline.generate(p, limit=6) for p in prompts))

        on_provider = Reference()
        async with Fleet(catalog, [on_provider], plan=plan, max_requests=16, private=True) as deferred:
            actual = await asyncio.gather(*(deferred.generate(p, limit=6) for p in prompts))
            metrics = dict(deferred.metrics)

        self.assertEqual(actual, expected)
        self.assertEqual(metrics["prefix_deferred"], 3)
        self.assertEqual(metrics["prefix_hits"], 3)
        self.assertEqual(metrics["reused_tokens"], 96)

    def test_leader_failure_and_follower_cancel_do_not_stall(self):
        asyncio.run(self._exercise_recovery())

    async def _exercise_recovery(self):
        catalog = Catalog.bundled()
        shared = tuple((i % 13) + 1 for i in range(24))
        p0 = shared + (30, 31)
        p1 = shared + (32, 33)
        p2 = shared + (34, 35)

        provider = GatedReference()
        provider.fail_first = True
        plan = self._plan(catalog, provider)
        async with Fleet(catalog, [provider], plan=plan, max_requests=16, private=True) as fleet:
            t0 = asyncio.create_task(fleet.generate(p0, limit=4))
            await provider.entered.wait()
            s1 = fleet.submit(p1, limit=4)
            t2 = asyncio.create_task(fleet.generate(p2, limit=4))
            s1.cancel()
            provider.release_gate.set()
            with self.assertRaises(RuntimeError):
                await t0
            out2 = await t2
            self.assertEqual(len(out2), 4)
