import asyncio
import importlib.util
import unittest

from evolve.library import Catalog
from evolve.providers.models import tiny
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.fleet import Fleet, capabilities, default_plan


@unittest.skipUnless(
    importlib.util.find_spec("torch") and importlib.util.find_spec("transformers"),
    "Requires PyTorch and Transformers",
)
class Batch(unittest.IsolatedAsyncioTestCase):
    async def test_ragged_incremental(self):
        for method in ("batched", "packed"):
            with self.subTest(method=method):
                await self.compare(method)

    async def compare(self, method):
        target = tiny(cache="copy")
        batched = tiny(cache=method)

        def request(i, length, size, state=None):
            return Invocation(Ticket(i, 0, 0, length), state, tuple(range(size)), 0, frozenset())

        def release(values):
            for provider, outputs in zip((target, batched), values, strict=True):
                for outcome in outputs:
                    provider.release(outcome.state)

        async def pair(rows):
            results = await asyncio.gather(target.step(rows[0]), batched.step(rows[1]))
            first, second = results
            self.assertEqual([x.tokens for x in first], [x.tokens for x in second])
            self.assertEqual([x.state.tokens for x in first], [x.state.tokens for x in second])
            self.assertEqual([x.state.next_token for x in first], [x.state.next_token for x in second])
            return results

        starts = (request(1, 0, 10), request(2, 0, 4), request(3, 0, 7))
        before = batched.launches
        initial = await pair((starts, starts))
        self.assertEqual(batched.launches - before, 1)
        second = await pair(
            [
                tuple(
                    request(x.ticket.request, len(x.state.tokens), size, x.state)
                    for x, size in zip(row, (7, 8, 3), strict=True)
                )
                for row in initial
            ]
        )
        release(initial)
        self.assertEqual(batched.input_tokens, 39)
        self.assertEqual(batched.launches - before, 2)
        decode = await pair(
            [
                tuple(
                    Invocation(
                        Ticket(x.ticket.request, 0, 0, len(x.state.tokens)), x.state, (), 3, frozenset()
                    )
                    for x in row
                )
                for row in second
            ]
        )
        release(second)
        self.assertEqual(batched.launches - before, 3)
        self.assertEqual(batched.input_tokens, 42)
        self.assertEqual(len({o.state.tensors[0].data_ptr() for o in decode[1]}), 3)
        raw = await batched.export(decode[1][0].state)
        moved = await batched.restore(raw, len(decode[1][0].state.tokens))
        self.assertEqual(moved.next_token, decode[1][0].state.next_token)
        batched.release(moved)
        release(decode)
        self.assertFalse(batched.live)

    async def test_stop_and_transfer(self):
        lib = Catalog.bundled()
        inputs = [tuple(range(n)) for n in (1, 6, 9, 14, 3)]

        async def outputs(devices):
            p = default_plan(lib, migrate=len(devices) > 1, context=capabilities(devices))
            async with Fleet(lib, devices, p) as f:
                return await asyncio.gather(*(f.generate(ids, limit=7, stop={3, 7}) for ids in inputs))

        reference = await outputs([tiny(cache="copy")])
        workers = [tiny(cache="batched", drafter="repeat", width=3), tiny(cache="batched")]
        self.assertEqual(await outputs(workers), reference)
        self.assertFalse(any(w.live for w in workers))
        packed = tiny(cache="packed")
        self.assertEqual(await outputs([workers[0], packed]), reference)
        self.assertGreater(packed.packed_rows, 0)
        self.assertFalse(packed.live)
