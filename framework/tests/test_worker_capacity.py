import asyncio
import unittest
from contextlib import asynccontextmanager

from evolve.library import Catalog
from evolve.providers.reference import Reference
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.fleet import Fleet
from evolve.runtime.network import Listener
from evolve.runtime.remote import Remote
from evolve.runtime.request import Busy


@asynccontextmanager
async def worker():
    model = Reference(capacity=2)
    listener = Listener(model, maximum=1)
    done = asyncio.get_running_loop().create_future()

    async def session(reader, writer):
        try:
            await listener.session(reader, writer)
            done.set_result(None)
        except Exception as error:
            done.set_exception(error)
        finally:
            writer.close()

    async with await asyncio.start_server(session, "127.0.0.1", 0) as server:
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        client = await Remote.attach(reader, writer)
        try:
            yield client
        finally:
            await client.close()
            await asyncio.wait_for(done, 5)
    assert not model.live


class WorkerCapacity(unittest.IsolatedAsyncioTestCase):
    async def test_worker_limit_reaches_coordinator(self):
        async with worker() as remote:
            self.assertEqual(remote.installation()["max_requests"], 1)
            async with Fleet(Catalog.bundled(), [remote], max_requests=10) as fleet:
                row = fleet.submit([2, 3], limit=4)
                with self.assertRaises(Busy):
                    fleet.submit([6], limit=3)
                self.assertEqual(len([v async for v in row]), 4)
                self.assertEqual(len(await fleet.generate([5], limit=3)), 3)
                self.assertTrue(fleet.ready)

    async def test_full_worker_preserves_live_handles(self):
        async with worker() as remote:

            def start(n):
                return Invocation(Ticket(n, 0, 0, 0), None, (1,), 0, frozenset())

            (first,) = await remote.step((start(1),))
            with self.assertRaises(Busy):
                await remote.step((start(2),))
            with self.assertRaises(Busy):
                await remote.restore(b"x", 1)
            self.assertEqual(await remote.barrier(), 1)
            row = Invocation(Ticket(1, 0, 0, 1), first.state, (), 1, frozenset())
            (result,) = await remote.step((row,))
            self.assertEqual(len(result.tokens), 1)
            remote.release(first.state)
            remote.release(result.state)
            self.assertEqual(await remote.barrier(), 0)
            self.assertFalse(remote.closed)
