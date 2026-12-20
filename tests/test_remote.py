import unittest
import zlib

from tests.test_serving import selected
from verified_serving.library import Catalog
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.remote import process


class Workers(unittest.IsolatedAsyncioTestCase):
    async def test_cross_process_migration(self):
        import asyncio

        catalog = Catalog.bundled()
        prompt = [6, 7, 8, 1] * 132
        async with Fleet(catalog, [Reference()]) as oracle:
            expected = await oracle.generate(prompt, limit=9)
        async with process("--drafter", "suffix") as a, process("--drafter", "repeat") as b:
            workers = [a, b]
            plan = selected(catalog, workers, chunk="prefill.fixed", move=True)
            async with Fleet(catalog, workers, plan) as engine:
                got = await asyncio.gather(*(engine.generate(prompt, limit=9) for _ in range(32)))
                self.assertEqual([expected] * 32, got)
                self.assertEqual(engine.metrics["transfers"], 32)
                expected_bytes = 32 * len(zlib.compress(bytes(prompt)))
                self.assertEqual(engine.metrics["encoded_bytes"], expected_bytes)
                self.assertEqual(engine.metrics["worker_payload_bytes"], 2 * expected_bytes)
                self.assertLess(expected_bytes, 32 * len(prompt))
                print("compressed payload for 32 moves", expected_bytes, "raw", 32 * len(prompt))
            self.assertEqual(await a.barrier(), 0)
            self.assertEqual(await b.barrier(), 0)
