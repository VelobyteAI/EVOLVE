import asyncio
import io
import json
import unittest
from dataclasses import replace

from verified_serving.library import Catalog
from verified_serving.providers.reference import Reference
from verified_serving.runtime.contract import Outcome
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.remote import Remote
from verified_serving.runtime.request import ServingError
from verified_serving.runtime.wire import frame, size
from verified_serving.worker import Worker


def message(stream):
    return json.loads(stream.read(size(stream.read(4))))


class WorkerState(unittest.IsolatedAsyncioTestCase):
    async def test_alias_to_another_requests_history_fails_without_releasing_that_request(self):
        class Alias(Reference):
            async def step(self, rows):
                if rows[0].prompt == (2,):
                    return (Outcome(rows[0].ticket, next(iter(self.live))),)
                return await super().step(rows)

        target = Alias(capacity=1)
        async with Fleet(Catalog.bundled(), [target]) as fleet:
            a = fleet.submit([1], limit=3)
            b = fleet.submit([2], limit=3)
            with self.assertRaisesRegex(ServingError, "Aliased"):
                await anext(b)
            self.assertEqual(len([token async for token in a]), 3)
            self.assertFalse(target.live)

    async def test_worker_opaque_non_text_payload(self):
        provider = Reference()
        data = bytes(range(256)) * 8
        stream = io.BytesIO(
            frame(dict(op="restore", offset=len(data), bytes=len(data)))
            + data
            + frame(dict(op="export", state=1))
            + frame(dict(op="release", state=1))
            + frame(dict(op="barrier"))
            + frame(dict(op="close"))
        )
        replies = io.BytesIO()
        await Worker(provider).serve(stream, replies)
        replies.seek(0)
        self.assertEqual(message(replies), dict(value=1))
        self.assertEqual(message(replies), dict(value=len(data)))
        self.assertEqual(replies.read(len(data)), data)
        self.assertEqual(message(replies), dict(value=0))
        self.assertEqual(message(replies), dict(value=0))
        self.assertFalse(provider.live)

    async def test_release_cannot_interleave_with_binary_transfer(self):
        started, resume = asyncio.Event(), asyncio.Event()

        class Writer(io.BytesIO):
            async def drain(self):
                started.set()
                await resume.wait()

        reader, writer = asyncio.StreamReader(), Writer()
        remote = Remote(reader, writer)
        remote.contract = replace(Reference().contract, max_transfer_bytes=2**20)
        old = remote._own(1)
        data = bytes(range(256)) * 4096
        task = asyncio.create_task(remote.restore(data, 1))
        await asyncio.wait_for(started.wait(), 2)
        remote.release(old)
        reader.feed_data(frame(dict(value=2)))
        resume.set()
        self.assertEqual((await task).key, 2)
        writer.seek(0)
        self.assertEqual(message(writer), dict(op="restore", offset=1, bytes=len(data)))
        self.assertEqual(writer.read(len(data)), data)
        self.assertEqual(message(writer), dict(op="release", state=1))

    async def test_truncated_worker_payload(self):
        worker = Worker(Reference())
        req = io.BytesIO(frame(dict(op="restore", bytes=10, offset=10)) + b"abc")
        out = io.BytesIO()
        await worker.serve(req, out)
        out.seek(0)
        self.assertIn("Truncated", message(out)["error"])
        self.assertFalse(worker.states)
