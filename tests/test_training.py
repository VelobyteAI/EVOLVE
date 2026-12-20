import asyncio
import unittest
from dataclasses import replace
from importlib.util import find_spec

from tests.fixture import controller
from verified_serving.library import Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Busy, Fleet
from verified_serving.runtime.training import Handoff, Memory


class Probe:
    released = False

    def measure(self, providers):
        return {0: Memory(1200, 64, 64) if self.released else Memory(1000, 128, 128)}

    def release(self, providers, mode):
        self.released = True

    def reserve(self, providers, mode):
        self.released = False

    def install(self, providers, weights):
        for provider in providers:
            provider.contract = replace(provider.contract, version="updated")

    def rebind(self, providers):
        assert not self.released


class Barriers(unittest.IsolatedAsyncioTestCase):
    async def test_discard_requires_new_weights(self):
        async with Fleet(Catalog.bundled(), [Reference()]) as engine:
            handoff = Handoff(engine, Probe())
            stream = engine.submit([1], limit=11)
            reports = await handoff.sleep(64, mode="discard")
            self.assertEqual(len([i async for i in stream]), 11)
            self.assertEqual(reports[0].observed, 64)
            with self.assertRaises(Busy):
                engine.submit([1], limit=3)
            await handoff.reserve_weights()
            with self.assertRaises(Invalid):
                await handoff.wake()
            await handoff.update_weights({})
            self.assertEqual(engine.contract.version, "affine-v1")
            await handoff.wake()
            self.assertEqual(engine.contract.version, "updated")

    async def test_unsupported_claim_stays_paused(self):
        async with Fleet(Catalog.bundled(), [Reference()]) as engine:
            handoff = Handoff(engine, Probe())
            with self.assertRaises(Invalid):
                await handoff.sleep(65)
            self.assertEqual(handoff.phase, "failed")
            with self.assertRaises(Busy):
                engine.submit([1], limit=1)
            with self.assertRaises(Invalid):
                await handoff.wake()


@unittest.skipUnless(find_spec("torch"), "Install the models extra")
class CudaTests(unittest.TestCase):
    def test_physical_release_and_update(self):
        import torch

        if not torch.cuda.is_available():
            self.skipTest("A CUDA device is required")
        from verified_serving.providers.cuda import CudaAllocator
        from verified_serving.providers.neural import Neural
        from verified_serving.providers.tensor import TensorStep

        class Model(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.embedding = torch.nn.Embedding(8192, 512)
                self.head = torch.nn.Linear(512, 8192)

            def forward(self, ids):
                return self.head(self.embedding(ids))

        async def check():
            predictor = Neural(Model(), vocabulary=8192, context=64, device="cuda", revision="fixed")
            original_predictor = predictor.installation()
            target = TensorStep(
                Model(),
                drafter=predictor,
                width=2,
                name="training",
                revision="v1",
                vocabulary=8192,
                context=64,
                capacity=2,
                device="cuda",
            )
            torch.cuda.empty_cache()
            async with (
                controller() as policy,
                Fleet(Catalog.bundled(), [target], controller=policy) as engine,
            ):
                lifecycle = Handoff(engine, CudaAllocator())
                original = await engine.generate([3], limit=3)
                version = target.contract.version
                for mode in ("offload", "discard"):
                    report = await lifecycle.sleep(8 * 1024**2, mode=mode)
                    self.assertEqual(next(predictor.module.parameters()).device.type, "cpu")
                    device = torch.cuda.current_device()
                    self.assertGreaterEqual(report[device].observed, report[device].minimum)
                    print("CUDA", mode, "measured bytes", report[device].observed)
                    # Allocate and touch a training buffer before giving memory back.
                    training = torch.ones(8 * 1024**2, dtype=torch.uint8, device="cuda")
                    self.assertEqual(training.sum().item(), training.numel())
                    del training
                    torch.cuda.empty_cache()
                    await lifecycle.reserve_weights()
                    if mode == "discard":
                        weights = {
                            key: torch.zeros_like(value, device="cpu")
                            for key, value in target.module.state_dict().items()
                        }
                        weights["head.bias"][42] = 1
                        await lifecycle.update_weights(weights)
                    with self.assertRaises(Busy):
                        engine.submit([3], limit=1)
                    await lifecycle.wake()
                    self.assertEqual(next(predictor.module.parameters()).device.type, "cuda")
                    self.assertEqual(predictor.installation(), original_predictor)
                    if mode == "offload":
                        self.assertEqual(await engine.generate([3], limit=3), original)
                        self.assertEqual(target.contract.version, version)
                    else:
                        self.assertNotEqual(target.contract.version, version)
                        self.assertEqual(await engine.generate([3], limit=3), (42, 42, 42))

                if policy:
                    self.assertGreater(policy.checked, 10)
                    print("CUDA handoff policy checks", policy.checked)

        asyncio.run(check())
