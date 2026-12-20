import asyncio
import tempfile
import unittest
from importlib.util import find_spec

from tests.test_serving import selected
from verified_serving.library import Catalog, Invalid
from verified_serving.providers import models
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.installation import load, pin


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class Models(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog.bundled()

    def oracle(self, model, prompt, limit):
        import torch

        generated = []
        with torch.inference_mode():
            for _ in range(limit):
                ids = torch.tensor([list(prompt) + generated], dtype=torch.long)
                generated.append(model(ids)[0, -1].argmax().item())
        return tuple(generated)

    async def _check(self, name, device):
        prompts = [[3, 2, 7, 2, 7], [5, 3, 1], [7, 3, 5], [7]]
        baseline = models.example(name)
        expected = [self.oracle(baseline, p, 8) for p in prompts]
        one = models.tiny(name, device=device, capacity=4, capture=True, drafter="suffix")
        two = models.tiny(name, device=device, capacity=4, drafter="repeat")
        self.assertTrue(one.capture.operations)
        self.assertEqual(one.capture.semantics, "structural-only")
        self.assertTrue(one.capture.ranges)
        workers = [one, two]
        for move in [False, True]:
            plan = selected(self.catalog, workers, move=move)
            async with Fleet(self.catalog, workers, plan) as fleet:
                got = await asyncio.gather(*(fleet.generate(p, limit=8) for p in prompts))
                self.assertEqual(got, expected)
            self.assertFalse(one.live or two.live)
        self.assertGreater(one.launches, 0)
        self.assertGreater(two.proposed, 0)
        with tempfile.TemporaryDirectory() as path:
            key = pin(path, self.catalog, plan, workers)
            self.assertEqual(load(path, key, workers)[1].id, plan.id)

    def test_llama_cpu(self):
        asyncio.run(self._check("tiny-llama", "cpu"))

    def test_recurrence_cpu(self):
        asyncio.run(self._check("tiny-scan", "cpu"))

    def test_models_cuda(self):
        import torch

        if not torch.cuda.is_available():
            self.skipTest("CUDA unavailable")
        for name in ["tiny-llama", "tiny-scan"]:
            with self.subTest(name=name):
                asyncio.run(self._check(name, "cuda"))

    def test_from_transformers(self):
        model = models.example()
        with tempfile.TemporaryDirectory() as path:
            model.inner.save_pretrained(path)
            step = models.from_transformers(path)
            self.assertEqual(step.contract.vocabulary, 64)
            prompt = [4, 12, 3]

            async def run():
                async with Fleet(self.catalog, [step]) as engine:
                    return await engine.generate(prompt, limit=3)

            self.assertEqual(asyncio.run(run()), self.oracle(model, prompt, 3))
        with self.assertRaisesRegex(Invalid, "immutable"):
            models.from_transformers("some/example", revision="main")
