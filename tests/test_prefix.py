import asyncio
import tempfile
import unittest
from dataclasses import replace
from importlib.util import find_spec

from verified_serving.library import PIPELINE, Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Fleet, capabilities, default_plan
from verified_serving.runtime.installation import load, pin


def selected(library, workers, **controls):
    search = library.search()
    choices = [
        search.choice("prefix.placement"),
        search.choice("prefill.reuse", controls),
        search.choice("local"),
        search.choice("generation"),
    ]
    return search.compose(PIPELINE, choices, context=capabilities(workers, private=True))


class Prefix(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.library = Catalog.bundled()

    async def test_private_authority_and_handoff_are_independent_guards(self):
        workers = [Reference()]
        plan = selected(self.library, workers)
        with self.assertRaisesRegex(Invalid, "Missing"):
            Fleet(self.library, workers, plan)
        with tempfile.TemporaryDirectory() as directory:
            key = pin(directory, self.library, plan, workers, private=True)
            with self.assertRaises(Invalid):
                load(directory, key, workers)
            self.assertEqual(load(directory, key, workers, private=True)[1].id, plan.id)
        workers[0].contract = replace(workers[0].contract, reusable=False)
        with self.assertRaises(Invalid):
            Fleet(self.library, workers, plan, private=True)
        with self.assertRaises(Invalid):
            self.library.search().compose(
                ["prefill"], [plan.choices[1]], incoming={"assigned"}, context={"reusable"}
            )

    async def test_longest_committed_prefix_route_and_eviction(self):
        workers = [Reference(drafter="ngram"), Reference(drafter="repeat")]
        async with Fleet(self.library, [Reference()]) as oracle:
            plan = selected(self.library, workers, minimum=2, kib=1, entries=2, tokens=2)
            async with Fleet(self.library, workers, plan, private=True) as fleet:

                async def check(tokens):
                    expected = await oracle.generate(tokens, limit=6)
                    self.assertEqual(expected, await fleet.generate(tokens, limit=6))
                    self.assertLessEqual(fleet.prefix.used, 1024)

                await check([1])
                self.assertEqual(fleet.prefix.used, 0)
                await check([1, 2])
                await check([1, 2, 3, 4])
                await check([1, 2, 3, 4, 5])
                await check([1, 2, 3, 4, 5])
                self.assertEqual(fleet.metrics["prefix_hits"], 3)
                self.assertEqual(fleet.metrics["reused_tokens"], 2 + 4 + 5)
                self.assertEqual(fleet.metrics["prefix_evictions"], 1)
                await check([1, 2])
                self.assertEqual(fleet.metrics["prefix_hits"], 3)
                await check([1] * 300)
                self.assertLessEqual(fleet.prefix.used, 1024)
                await fleet.drain()
                self.assertEqual(fleet.prefix.used, 0)
                self.assertFalse(fleet.prefix.saved)
        self.assertFalse(any(p.live for p in workers))

    async def test_cancellation_during_reuse(self):
        class Paused(Reference):
            async def restore(self, data, offset):
                state = await super().restore(data, offset)
                started.set()
                await resume.wait()
                return state

        started, resume = asyncio.Event(), asyncio.Event()
        workers = [Paused()]
        async with Fleet(self.library, workers, selected(self.library, workers), private=True) as fleet:
            await fleet.generate([1, 2, 3], limit=2)
            stream = fleet.submit([1, 2, 3, 4], limit=2)
            await asyncio.wait_for(started.wait(), 5)
            stream.cancel()
            self.assertTrue(workers[0].live)
            resume.set()
            await asyncio.wait_for(fleet.drain(), 5)
            self.assertFalse(workers[0].live)
            self.assertEqual([x async for x in stream], [])
            self.assertEqual(stream.result.reason, "cancelled")

    async def test_exact_hit_still_transfers(self):
        workers = [Reference(drafter="ngram"), Reference()]
        plan = default_plan(
            self.library, reuse=True, migrate=True, context=capabilities(workers, private=True)
        )
        async with Fleet(self.library, workers, plan, private=True) as fleet:
            old = await fleet.generate([4, 5, 6], limit=14)
            new = await fleet.generate([4, 5, 6], limit=14)
            self.assertEqual(old, new)
            self.assertEqual(fleet.metrics["prefix_hits"], 1)
            self.assertEqual(fleet.metrics["transfers"], 2)
            self.assertEqual(fleet.instances[0].steps, 1)
            self.assertFalse(any(p.live for p in workers))


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class Attention(unittest.TestCase):
    def test_copied_attention_restore_skips_prefill(self):
        import torch

        from verified_serving.providers.models import tiny

        async def run(device):
            library = Catalog.bundled()
            model = tiny(device=device, cache="copy", drafter="ngram")
            workers = [model]
            async with Fleet(library, workers, selected(library, workers), private=True) as engine:
                initial = model.launches
                first = await engine.generate([1, 2, 3, 4], limit=5)
                midpoint = model.launches
                second = await engine.generate([1, 2, 3, 4], limit=5)
                self.assertEqual(first, second)
                self.assertEqual(engine.metrics["prefix_hits"], 1)
                self.assertEqual(midpoint - initial, model.launches - midpoint + 1)
                self.assertFalse(model.live)
                print(device, "cold vs warm target calls", midpoint - initial, model.launches - midpoint)

        asyncio.run(run("cpu"))
        if torch.cuda.is_available():
            asyncio.run(run("cuda"))
