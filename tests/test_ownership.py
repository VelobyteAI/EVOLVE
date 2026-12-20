import asyncio
import unittest

from tests.test_serving import Gate, selected
from verified_serving.library import Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import Busy, Fleet
from verified_serving.runtime.request import ServingError


class Ownership(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = Catalog.bundled()

    async def test_repeated_cancellation_cannot_leave_borrowed_buffers_on_a_thread(self):
        import threading

        from verified_serving.runtime.completion import complete

        active = asyncio.Event()
        resume = threading.Event()
        done = threading.Event()
        loop = asyncio.get_running_loop()

        def worker():
            loop.call_soon_threadsafe(active.set)
            resume.wait(timeout=10)
            done.set()

        task = asyncio.create_task(complete(worker))
        try:
            await asyncio.wait_for(active.wait(), 5)
            for _ in range(3):
                task.cancel()
                await asyncio.sleep(0)
                self.assertFalse(task.done() or done.is_set())
        finally:
            resume.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(done.is_set())

    async def test_cancelled_drain_waiter_cannot_release_worker_buffers(self):
        gate = Gate()
        async with Fleet(self.catalog, [gate]) as fleet:
            stream = fleet.submit([4], limit=3)
            await asyncio.wait_for(gate.started.wait(), 5)
            waiter = asyncio.create_task(fleet.drain(cancel=True))
            await asyncio.sleep(0)
            waiter.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiter
            self.assertEqual(len(gate.live), 1)
            self.assertEqual(fleet.metrics["retired"], 0)
            gate.resume.set()
            await asyncio.wait_for(fleet.drain(), 5)
            self.assertEqual([t async for t in stream], [])
            self.assertEqual(stream.result.reason, "cancelled")
            self.assertEqual(fleet.metrics["retired"], 1)
            self.assertFalse(gate.live)

    async def test_provider_cancellation_does_not_strand_queue(self):
        class Interrupted(Reference):
            once = True

            async def step(self, rows):
                if self.once:
                    self.once = False
                    raise asyncio.CancelledError
                return await super().step(rows)

        provider = Interrupted(capacity=1)
        async with Fleet(self.catalog, [provider]) as fleet:
            first = fleet.submit([7], limit=1)
            second = fleet.submit([4], limit=2)
            with self.assertRaises(ServingError):
                await anext(first)
            async with asyncio.timeout(5):
                self.assertEqual(len([t async for t in second]), 2)
            self.assertFalse(provider.live)

    async def test_serialized_providers_and_no_cross_worker_lock_cycle(self):
        class Exclusive(Reference):
            in_use = False

            async def run(self, work, *args):
                if self.in_use:
                    raise RuntimeError("Overlapping provider entry")
                self.in_use = True
                try:
                    await asyncio.sleep(0)
                    return await work(*args)
                finally:
                    self.in_use = False

            async def step(self, rows):
                return await self.run(super().step, rows)

            async def restore(self, data, offset):
                return await self.run(super().restore, data, offset)

            async def export(self, state):
                return await self.run(super().export, state)

        replicas = [Exclusive(capacity=2), Exclusive(capacity=2)]
        plan = selected(self.catalog, replicas, move=True)
        async with Fleet(self.catalog, replicas, plan) as fleet:
            async with asyncio.timeout(5):
                outputs = await asyncio.gather(*(fleet.generate([i], limit=4) for i in range(16)))
            self.assertTrue(all(len(o) == 4 for o in outputs))
            self.assertEqual(fleet.metrics["transfers"], 16)
            self.assertFalse(any(r.live for r in replicas))

    async def test_reject_interleaved_consumers(self):
        gate = Gate()
        async with Fleet(self.catalog, [gate]) as fleet:
            stream = fleet.submit([4], limit=2)
            first = asyncio.create_task(anext(stream))
            await asyncio.wait_for(gate.started.wait(), 5)
            try:
                with self.assertRaises(Invalid):
                    await anext(stream)
            finally:
                gate.resume.set()
            self.assertIsInstance(await first, int)
            self.assertEqual(len([t async for t in stream]), 1)

    async def test_readiness_checks_required_destinations(self):
        providers = [Reference(), Reference(), Reference()]
        plan = selected(self.catalog, providers, move=True)
        async with Fleet(self.catalog, providers, plan) as fleet:
            providers[0].closed = True
            self.assertTrue(fleet.ready)
            self.assertEqual(len(await fleet.generate([5], limit=2)), 2)
            fleet.instances[1].draining = True
            self.assertFalse(fleet.ready)
            with self.assertRaises(Busy):
                fleet.submit([2], limit=2)
            self.assertEqual(fleet.metrics["admitted"], 1)
