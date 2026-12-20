import asyncio
import random
import unittest

from tests.test_serving import selected
from verified_serving.library import Catalog
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Fleet


def oracle(prompt, limit, stop):
    hidden = 0
    tokens = []
    for x in prompt:
        hidden = (33 * hidden + x + 17) % 256
    for _ in range(limit):
        x = (17 * hidden + 11) % 256
        hidden = (hidden * 33 + x + 17) % 256
        tokens.append(x)
        if x in stop:
            break
    return tuple(tokens)


class Yielding(Reference):
    async def step(self, rows):
        await asyncio.sleep(0)
        result = await super().step(rows)
        await asyncio.sleep(0)
        return result

    async def restore(self, payload, offset):
        await asyncio.sleep(0)
        return await super().restore(payload, offset)


class Interleaved(unittest.IsolatedAsyncioTestCase):
    async def test_stop_cancel_migrate_compete_for_the_same_workers(self):
        lib = Catalog.bundled()
        workers = [Yielding(capacity=4, drafter=d) for d in ("suffix", "ngram", "repeat")]
        plan = selected(lib, workers, move=True, policy="least_loaded", n=5)
        rng = random.Random(279191)
        moved = cancelled = completed = stopped = 0
        async with Fleet(lib, workers, plan) as fleet:

            async def request(i, prompt, limit, stop):
                nonlocal moved, cancelled, completed, stopped
                expected = oracle(prompt, limit, stop)
                observed = []
                async with fleet.submit(prompt, limit=limit, stop=stop) as stream:
                    async for token in stream:
                        observed.append(token)
                        self.assertEqual(tuple(observed), expected[: len(observed)])
                        if i % 3 == 0 and len(observed) == 1:
                            stream.cancel()
                        if i % 3 == 1 and len(observed) in (1, 5):
                            item = fleet._requests.get(stream.id)
                            if item and not item.closed and not item.moving and item.next_owner is None:
                                fleet.request_move(stream.id, (item.owner + 1) % len(workers))
                                moved += 1
                        if i % 2:
                            await asyncio.sleep(0)
                if stream.result.reason == "cancelled":
                    cancelled += 1
                    self.assertEqual(i % 3, 0)
                else:
                    self.assertEqual(tuple(observed), expected)
                    self.assertEqual(stream.result.reason, "stop" if expected[-1] in stop else "length")
                    completed += 1
                    stopped += stream.result.reason == "stop"

            tasks = []
            for i in range(54):
                prompt = tuple(rng.randrange(256) for _ in range(1 + i * 7))
                limit = rng.randrange(10, 20)
                stop = (oracle(prompt, 3, ())[-1],) if i % 4 == 0 else ()
                tasks.append(request(i, prompt, limit, stop))
            async with asyncio.timeout(20):
                await asyncio.gather(*tasks)
                await fleet.drain()
            self.assertGreater(min(moved, cancelled, completed, stopped), 0)
            self.assertGreater(fleet.metrics["transfers"], len(tasks))
            self.assertEqual(fleet.metrics["retired"], len(tasks))
            self.assertFalse(any(p.live for p in workers))
