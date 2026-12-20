import asyncio
import unittest
from contextlib import asynccontextmanager

from evolve.library import Catalog
from evolve.providers.reference import Reference
from evolve.runtime.contract import Invocation, Ticket
from evolve.runtime.fleet import Fleet
from evolve.runtime.group import Group
from evolve.runtime.network import Listener
from evolve.runtime.remote import Remote
from evolve.runtime.request import Busy


@asynccontextmanager
async def worker(maximum=1):
    model = Reference(capacity=2)
    listener = Listener(model, maximum=maximum)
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
    async def test_nested_group_routes_to_each_available_slot(self):
        catalog = Catalog.bundled()
        async with worker() as a, worker() as b:
            inner = Group(catalog, [a, b])
            outer = Group(catalog, [inner])
            async with Fleet(catalog, [outer]) as fleet:
                first = fleet.submit([2, 3], limit=5)
                second = fleet.submit([4, 5], limit=3)
                with self.assertRaises(Busy):
                    fleet.submit([4], limit=1)
                self.assertEqual(len([v async for v in first]), 5)
                self.assertEqual(len([v async for v in second]), 3)
            x, y = await asyncio.gather(inner.restore(b"a", 1), inner.restore(b"b", 1))
            self.assertNotEqual(x.member, y.member)
            inner.release(x)
            inner.release(y)
            await inner.release_barrier()

    async def test_group_preserves_a_required_migration_slot(self):
        from evolve.runtime.fleet import capabilities, default_plan

        catalog = Catalog.bundled()
        async with worker() as a, worker() as b:
            plan = default_plan(catalog, context=capabilities([a, b]), migrate=True)
            group = Group(catalog, [a, b], plan)
            async with Fleet(catalog, [group]) as fleet:
                row = fleet.submit([1], limit=4)
                with self.assertRaises(Busy):
                    fleet.submit([4], limit=1)
                self.assertEqual(len([v async for v in row]), 4)
            self.assertEqual(group.stats["transfers"], 1)

    async def test_two_members_hold_both_migrations_in_flight(self):
        from evolve.runtime.fleet import capabilities, default_plan

        catalog = Catalog.bundled()
        for left, right in [(2, 2), (2, 3), (3, 2)]:
            async with worker(left) as a, worker(right) as b:
                plan = default_plan(catalog, context=capabilities([a, b]), migrate=True)
                group = Group(catalog, [a, b], plan)
                async with Fleet(catalog, [group]) as fleet:
                    rows = [fleet.submit([i + 1], limit=4) for i in range(2)]
                    with self.assertRaises(Busy):
                        fleet.submit([8], limit=2)
                    for row in rows:
                        self.assertEqual(len([v async for v in row]), 4)
                self.assertEqual(group.stats["transfers"], 2)
                self.assertFalse(group.live or a.live or b.live)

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
