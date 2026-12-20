import asyncio
import importlib.util
import unittest

from evolve.library import Catalog, Invalid
from evolve.providers.models import tiny
from evolve.providers.space import configured
from evolve.runtime.fleet import Fleet


class GraphDomain(unittest.TestCase):
    def test_graph_axes_follow_the_target(self):
        source = configured("tiny-llama", devices=("cpu", "cuda"))
        catalog = source.catalog()
        family = catalog.family(source.name)
        family.domain.bind(dict(cache="graph", graph_tokens=64, graph_entries=2, device="cuda"))
        for point in (
            dict(cache="graph", device="cpu", graph_tokens=64, graph_entries=2),
            dict(cache="graph", device="cuda", graph_tokens=64),
            dict(cache="packed", graph_tokens=64),
        ):
            with self.assertRaises(Invalid):
                family.domain.bind(point)
        self.assertNotIn("graph_entries", configured("tiny-llama").domain.parameters)


@unittest.skipUnless(
    importlib.util.find_spec("torch") and importlib.util.find_spec("transformers"), "Needs Torch models"
)
class Graph(unittest.IsolatedAsyncioTestCase):
    async def test_replay_extent_eviction_and_eager_composition(self):
        import torch

        if not torch.cuda.is_available():
            self.skipTest("Needs a CUDA device")
        catalog = Catalog.bundled()
        baseline = tiny(cache="packed", device="cuda:0")
        fast = tiny(cache="graph", graph_tokens=20, graph_entries=1, device="cuda:0")
        self.assertNotEqual(baseline.contract.wire_id, fast.contract.wire_id)

        async def batch(fleet, size):
            return await asyncio.gather(*(fleet.generate([i] * (14 + i), limit=10) for i in range(size)))

        async with Fleet(catalog, [fast]) as fleet, Fleet(catalog, [baseline]) as oracle:
            for size in (1, 3, 1):
                self.assertEqual(await batch(fleet, size), await batch(oracle, size))
                self.assertLessEqual(len(fast.graphs), 1)
        self.assertGreaterEqual(fast.captures, 3)
        self.assertGreater(fast.replays, fast.captures)
        self.assertGreater(fast.forward_rows, fast.replay_rows)
        self.assertFalse(fast.live)
