import asyncio
import unittest
from dataclasses import replace

from verified_serving.library import PIPELINE, Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.contract import Ticket
from verified_serving.runtime.fleet import Busy, Fleet, capabilities
from verified_serving.runtime.request import ServingError
from verified_serving.runtime.transfer import Transfer


class Gate(Reference):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.resume = asyncio.Event()

    async def step(self, rows):
        results = await super().step(rows)
        self.started.set()
        await self.resume.wait()
        return results


def selected(catalog, replicas, *, chunk="prefill.blocks", move=False, policy="round_robin", n=5):
    search = catalog.search()
    point = search.choice
    choices = [
        point("placement", {"selection": policy}),
        point(chunk),
        point("migrate", {"encoding": "zlib"}) if move else point("local"),
        point("generation", {"grant": n}),
    ]
    return search.compose(PIPELINE, choices, context=capabilities(replicas))


class Serving(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.library = Catalog.bundled()

    async def test_requests_are_isolated_and_commit_exactly_once(self):
        workers = [Reference(drafter="repeat", capacity=5), Reference(drafter="suffix", capacity=5)]
        prompts = [(1, 2, i, 2, i) * 200 for i in range(32)]
        async with Fleet(self.library, [Reference()]) as oracle:
            expected = [await oracle.generate(p, limit=17) for p in prompts]
        for moving in [True, False]:
            for policy in ["affinity", "round_robin", "least_loaded"]:
                plan = selected(self.library, workers, chunk="prefill.fixed", move=moving, policy=policy)
                async with Fleet(self.library, workers, plan) as engine:
                    outputs = await asyncio.gather(*(engine.generate(p, limit=17) for p in prompts))
                    self.assertEqual(outputs, expected)
                    self.assertEqual(engine.metrics["transfers"], len(prompts) if moving else 0)
                    self.assertEqual(engine.metrics["admitted"], engine.metrics["retired"])
                self.assertTrue(all(not w.live for w in workers))

    async def test_predictor_cannot_change_output(self):
        def accurate(tokens, n):
            hidden = Reference.fold(0, tokens)
            for _ in range(n):
                token = (hidden * 17 + 11) % 256
                yield token
                hidden = Reference.fold(hidden, (token,))

        async with Fleet(self.library, [Reference()]) as engine:
            expected = await engine.generate([12], limit=24)
        target = Reference(drafter=accurate, width=9)
        async with Fleet(self.library, [target]) as engine:
            self.assertEqual(expected, await engine.generate([12], limit=24))
            self.assertGreater(target.accepted, 1)
            cutoff = expected.index(expected[2])
            self.assertEqual(
                expected[: cutoff + 1], await engine.generate([12], limit=24, stop=[expected[2]])
            )
        self.assertFalse(target.live)

    async def test_cancellation_holds_borrow_until_completion(self):
        gate = Gate()
        async with Fleet(self.library, [gate], max_requests=1) as engine:
            stream = engine.submit([3], limit=9)
            await gate.started.wait()
            stream.cancel()
            self.assertTrue(gate.live)
            with self.assertRaises(Busy):
                engine.submit([4], limit=1)
            gate.resume.set()
            await engine.drain()
            self.assertEqual([t async for t in stream], [])
            self.assertEqual(stream.result.reason, "cancelled")
            self.assertFalse(gate.live)

    async def test_rejected_bad_completion(self):
        class Bad(Reference):
            async def step(self, rows):
                out = (await super().step(rows))[0]
                return (replace(out, ticket=replace(out.ticket, epoch=44)),)

        target = Bad()
        async with Fleet(self.library, [target]) as engine:
            with self.assertRaisesRegex(ServingError, "ticket"):
                await engine.generate([3], limit=2)
        self.assertFalse(target.live)

    async def test_fail_closed_on_placement(self):
        with self.assertRaises(Invalid):
            Fleet(self.library, [Reference(), Reference(context=100)])
        workers = [Reference(), Reference()]
        plan = selected(self.library, workers, move=True)
        with self.assertRaises(Invalid):
            Fleet(self.library, [Reference()], plan)
        async with Fleet(self.library, workers, plan) as engine:
            engine.instances[1].draining = True
            with self.assertRaisesRegex(ServingError, "eligible"):
                await engine.generate([3, 4], limit=2)
        self.assertFalse(any(w.live for w in workers))

    async def test_backpressure_and_invalid_requests(self):
        async with Fleet(self.library, [Reference(context=8)], max_requests=1) as engine:
            for prompt in ([], [256], [False], [1] * 8):
                with self.assertRaises(Invalid):
                    engine.submit(prompt, limit=1)
            stream = engine.submit([1], limit=7)
            with self.assertRaises(Busy):
                engine.submit([1], limit=1)
            self.assertEqual(len([x async for x in stream]), 7)
            self.assertEqual(stream.result.reason, "length")

    async def test_cancellation_during_transfer(self):
        class DelayedRestore(Gate):
            async def restore(self, payload, offset):
                owner = await super().restore(payload, offset)
                self.started.set()
                await self.resume.wait()
                return owner

        source, dest = Reference(), DelayedRestore()
        pool = [source, dest]
        async with Fleet(self.library, pool, selected(self.library, pool, move=True)) as engine:
            stream = engine.submit([1], limit=8)
            await dest.started.wait()
            stream.cancel()
            self.assertTrue(source.live and dest.live)
            dest.resume.set()
            await engine.drain()
            self.assertFalse(source.live or dest.live)

    def test_transfer_identity_and_integrity(self):
        spec = Reference().contract
        ticket = Ticket(5, 2, 3, 1)
        package = Transfer.pack(spec, ticket, b"testing", "zlib")
        self.assertEqual(package.unpack(spec, ticket), b"testing")
        with self.assertRaises(Invalid):
            package.unpack(replace(spec, version="next"), ticket)
        with self.assertRaises(Invalid):
            package.unpack(spec, replace(ticket, owner=7))
        with self.assertRaises(Invalid):
            replace(package, checksum="bad").unpack(spec, ticket)
        with self.assertRaises(Invalid):
            replace(package, payload=package.payload + b"more").unpack(spec, ticket)
