import asyncio
import io
import unittest
from dataclasses import asdict

from verified_serving.library import Catalog, Invalid
from verified_serving.providers.reference import Reference
from verified_serving.runtime.contract import Invocation, Ticket
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.remote import Remote
from verified_serving.runtime.request import Busy, ServingError
from verified_serving.runtime.wire import frame


class Failures(unittest.IsolatedAsyncioTestCase):
    async def test_uncertain_release_is_never_retried(self):
        class Uncertain(Reference):
            def release(self, state):
                super().release(state)
                if len(state.tokens) == 1:
                    raise RuntimeError("release failed at the device boundary")

        provider = Uncertain(capacity=1)
        fleet = Fleet(Catalog.bundled(), [provider])
        streams = [fleet.submit([i], limit=9) for i in range(3)]
        async with asyncio.timeout(5):
            for stream in streams:
                with self.assertRaisesRegex(ServingError, "device boundary"):
                    _ = [t async for t in stream]
            with self.assertRaisesRegex(ServingError, "rebuild"):
                await fleet.close()
        self.assertFalse(fleet.ready)
        self.assertEqual(fleet.metrics["fatal_errors"], 1)
        self.assertEqual(len(fleet.instances[0].ownership.quarantined), 3)
        self.assertFalse(provider.live)
        self.assertFalse(fleet._requests)

    async def test_background_task_failure_revokes_outstanding_streams(self):
        fleet = Fleet(Catalog.bundled(), [Reference()])

        async def failed():
            raise RuntimeError("invariant failure")

        fleet.instances[0]._pump = failed
        async with asyncio.timeout(5):
            stream = fleet.submit([1], limit=2)
            with self.assertRaisesRegex(ServingError, "invariant failure"):
                await anext(stream)
            with self.assertRaises(Busy):
                fleet.submit([2], limit=2)
            with self.assertRaisesRegex(ServingError, "rebuild"):
                await fleet.close()

    async def test_drain_needs_acknowledgement_from_the_device_owner(self):
        class BrokenBarrier(Reference):
            async def release_barrier(self):
                raise RuntimeError("remote process did not confirm release")

        fleet = Fleet(Catalog.bundled(), [BrokenBarrier()])
        await fleet.generate([1], limit=1)
        with self.assertRaisesRegex(ServingError, "confirm release"):
            await fleet.drain()
        self.assertFalse(fleet.ready)
        self.assertIsInstance(fleet.fault, RuntimeError)
        with self.assertRaisesRegex(ServingError, "rebuild"):
            await fleet.close()

    async def test_remote_step_adopts_all_or_no_handles(self):
        class Writer(io.BytesIO):
            async def drain(self):
                pass

        reader, writer = asyncio.StreamReader(), Writer()
        remote = Remote(reader, writer)
        remote.contract = Reference().contract
        rows = tuple(Invocation(Ticket(i, 0, 0, 0), None, (1,), 0, frozenset()) for i in (1, 2))
        original = remote._own(41)
        response = [dict(ticket=asdict(row.ticket), state=3, tokens=[]) for row in rows]
        reader.feed_data(frame(dict(value=response)))
        with self.assertRaisesRegex(Invalid, "Duplicate worker handle"):
            await remote.step(rows)
        self.assertTrue(remote.closed)
        self.assertEqual(remote.live, {41: original})
        remote.release(original)
        self.assertFalse(remote.live)
