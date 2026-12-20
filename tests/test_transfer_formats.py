import asyncio
import unittest
from dataclasses import replace
from importlib.util import find_spec

from verified_serving.library import Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.contract import State
from verified_serving.runtime.fleet import Fleet, capabilities, default_plan


class TransferFormats(unittest.IsolatedAsyncioTestCase):
    async def test_different_private_state_and_capacity(self):
        catalog = Catalog.bundled()
        a = Reference(drafter="repeat", capacity=1)
        b = Reference(drafter="suffix", capacity=8)
        b.contract = replace(
            b.contract, states=(*b.contract.states, State("hint", "u32", transfer="reconstruct"))
        )
        self.assertNotEqual(a.contract.id, b.contract.id)
        self.assertEqual(a.contract.wire_id, b.contract.wire_id)
        workers = [a, b]
        moving = default_plan(catalog, migrate=True, context=capabilities(workers))
        async with Fleet(catalog, [Reference()]) as oracle:
            expected = [await oracle.generate([i], limit=4) for i in range(16)]
        async with Fleet(catalog, workers, moving) as fleet:
            result = await asyncio.gather(*(fleet.generate([i], limit=4) for i in range(16)))
            self.assertEqual(result, expected)
            self.assertEqual(fleet.metrics["transfers"], 16)

    async def test_schema_disagreement_allows_local_only(self):
        catalog = Catalog.bundled()
        a, b = Reference(), Reference()
        workers = [a, b]
        moving = default_plan(catalog, migrate=True, context=capabilities(workers))
        b.contract = replace(b.contract, transfer_format="different.v1")
        self.assertNotIn("portable", capabilities(workers))
        with self.assertRaises(Invalid):
            Fleet(catalog, workers, moving)
        async with Fleet(catalog, workers) as fleet:
            await fleet.generate([1], limit=1)
            self.assertEqual(fleet.metrics["transfers"], 0)

    async def test_service_identity_overrides_shared_encoding(self):
        a, b = Reference(), Reference()
        for change in (dict(version="different"), dict(observations="sample"), dict(vocabulary=12)):
            b.contract = replace(a.contract, **change)
            self.assertNotEqual(a.contract.wire_id, b.contract.wire_id)
            with self.assertRaisesRegex(Invalid, "Incompatible replica"):
                Fleet(Catalog.bundled(), [a, b])


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class TensorFormats(unittest.TestCase):
    def run_pair(self, device):
        from verified_serving.providers.models import tiny

        async def run():
            catalog = Catalog.bundled()
            plain = tiny("tiny-llama", capacity=1, device="cpu", drafter="suffix")
            cached = tiny("tiny-llama", capacity=2, device=device, cache="reconstruct", drafter="repeat")
            prompts = [(1, i, 4, 5) for i in range(4)]
            workers = [plain, cached]
            async with Fleet(catalog, [plain]) as oracle:
                expected = [await oracle.generate(p, limit=6) for p in prompts]
            moving = default_plan(catalog, migrate=True, context=capabilities(workers))
            async with Fleet(catalog, workers, moving) as fleet:
                observed = await asyncio.gather(*(fleet.generate(p, limit=6) for p in prompts))
                self.assertEqual(fleet.metrics["transfers"], len(prompts))
                self.assertEqual(observed, expected)
                self.assertFalse(plain.live or cached.live)
            print(
                f"Bidirectional prefix CPU <-> full attention {device}, {len(prompts)} calls, {len(observed[0])} tokens each"
            )

        asyncio.run(run())

    def test_cpu(self):
        self.run_pair("cpu")

    def test_cpu_cuda(self):
        import torch

        if not torch.cuda.is_available():
            self.skipTest("CUDA device required")
        self.run_pair("cuda")
