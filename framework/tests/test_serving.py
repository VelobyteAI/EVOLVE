import asyncio
import json
import os
import secrets
import sqlite3
from contextlib import closing
from unittest.mock import patch

from evolve.cli import parser
from evolve.cli.config import configure, plans
from evolve.cli.control import exchange, listen
from evolve.cli.profiling import administrator, capture
from evolve.library import Catalog, Invalid
from evolve.observation.probes import probes
from evolve.protocol.codec import Bytes
from evolve.protocol.service import Text
from evolve.providers.reference import Reference
from evolve.runtime.fleet import Fleet, capabilities
from evolve.runtime.live import Control
from evolve.runtime.training import Handoff, Memory

from .support import Deployment


class LocalPool:
    def __init__(self):
        self.storage = bytearray(1024)

    def release(self, providers, mode):
        self.storage.clear()

    def reserve(self, providers, mode):
        self.storage = bytearray(1024)

    def measure(self, providers):
        size = len(self.storage)
        return {0: Memory(1024 - size, size, size)}

    def rebind(self, providers):
        if not self.storage:
            raise RuntimeError("Missing storage")


class Paused(Reference):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        self.fail = False

    async def step(self, rows):
        self.started.set()
        await self.resume.wait()
        if self.fail:
            raise RuntimeError("internal error")
        return await super().step(rows)


async def request(app, path, body=None, *, headers=(), disconnect=False):
    messages = asyncio.Queue()
    messages.put_nowait(dict(type="http.request", body=json.dumps(body).encode()))
    if disconnect:
        messages.put_nowait(dict(type="http.disconnect"))
    response = []

    async def send(message):
        response.append(message)

    scope = dict(type="http", path=path, method="GET" if body is None else "POST", headers=headers)
    await app(scope, messages.get, send)
    return response[0]["status"], b"".join(part["body"] for part in response[1:])


class Serving(Deployment):
    def test_switch_while_streaming_and_extract_locally(self):
        token = secrets.token_hex(32)
        args = parser().parse_args(
            ["serve", "--config", str(self.config), "--profile-token-env", "TEST_PROFILE"]
        )
        configure(args)
        with patch.dict(os.environ, TEST_PROFILE=token), capture(args):
            asyncio.run(self.exercise(args, token))

    async def exercise(self, args, token):
        catalog = Catalog.bundled()
        provider = Paused()
        options = plans(args, catalog, capabilities([provider]))
        service = Fleet(catalog, [provider], options[0], max_requests=1)
        control = Control(service, catalog, options)
        Handoff(service, LocalPool())
        app = administrator(args, Text(service, Bytes(), "service"))
        path = self.home / "control"
        url = "/v1/chat/completions"
        payload = dict(model="service", messages=[dict(role="user", content="private text")], max_tokens=13)
        header = [(b"authorization", b"Bearer " + token.encode())]

        async def profile(operation, status=200):
            code, body = await request(app, "/admin/profile/" + operation, {}, headers=header)
            self.assertEqual(code, status)
            return json.loads(body)

        async with asyncio.timeout(15), service, listen(control, path):
            self.assertEqual((await request(app, "/ready"))[0], 200)
            self.assertEqual((await request(app, "/admin/profile/start", {}))[0], 401)
            await profile("start")
            await profile("start", 409)
            label = probes.declare("example.requests", unit="count")
            self.assertTrue(probes.counter(label, 1))
            before = await exchange(path, dict(action="plans"))
            target = next(p["id"] for p in before["candidates"] if p["id"] != before["plan"])
            streaming = dict(payload, stream=True, stream_options=dict(include_usage=True))
            pending = asyncio.create_task(request(app, url, streaming))
            try:
                await provider.started.wait()
                self.assertEqual((await request(app, url, payload))[0], 429)
                change = dict(action="activate", plan=target, expected=before["revision"])
                selected = await exchange(path, change)
                self.assertEqual(selected["plan"], target)
                with self.assertRaises(Invalid):
                    await exchange(path, change)
            finally:
                provider.resume.set()
            code, raw = await pending
            self.assertEqual(code, 200)
            chunks = raw.decode().split("\n\n")
            self.assertEqual(chunks[-2:], ["data: [DONE]", ""])
            events = [json.loads(line.removeprefix("data: ")) for line in chunks[:-2]]
            text = "".join(row["delta"].get("content", "") for event in events for row in event["choices"])
            status, raw = await request(app, url, payload)
            self.assertEqual(status, 200)
            full = json.loads(raw)
            self.assertEqual(text, full["choices"][0]["message"]["content"])
            self.assertEqual(events[-1]["usage"], full["usage"])
            self.assertEqual(full["usage"]["completion_tokens"], 13)
            stats = (await exchange(path, dict(action="stats")))["counters"]
            self.assertEqual([stats[k]["generated_tokens"] for k in (target, before["plan"])], [13, 13])
            rolled = await exchange(
                path, dict(action="activate", plan=before["plan"], expected=selected["revision"])
            )
            self.assertEqual(rolled["plan"], before["plan"])

            sleep = await exchange(
                path, dict(action="sleep", minimum_bytes=1024, expected=rolled["revision"])
            )
            self.assertEqual(sleep["released_bytes"], {"0": 1024})
            self.assertEqual((await request(app, url, payload))[0], 503)
            wake = await exchange(path, dict(action="wake", expected=sleep["revision"]))
            self.assertTrue(wake["ready"])
            self.assertEqual(wake["contract"], before["contract"])

            provider.fail = True
            failure, body = await request(app, url, payload)
            self.assertEqual(failure, 500)
            self.assertNotIn(b"internal error", body)
            provider.fail = False
            provider.resume.clear()
            try:
                await request(app, url, streaming, disconnect=True)
            finally:
                provider.resume.set()
            await service.drain()
            self.assertEqual((await request(app, "/ready"))[0], 503)
            stats = (await exchange(path, dict(action="stats")))["counters"][before["plan"]]
            self.assertEqual((stats["cancelled"], stats["error"], stats["in_flight"]), (1, 1, 0))
            await profile("stop")
            output = await profile("dump")
            self.assertEqual(output["recorder"]["dropped"], 0)
            root = args.profile.trace.root
            with closing(sqlite3.connect(root / output["database"])) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM requests").fetchone()[0], 4)
                self.assertGreater(db.execute("SELECT count(*) FROM steps").fetchone()[0], 1)
                self.assertGreaterEqual(db.execute("SELECT count(*) FROM router").fetchone()[0], 4)
                events = [json.loads(row[0]) for row in db.execute("SELECT event FROM probes")]
                self.assertIn((label, 1), [(e["kind"], e["value"]) for e in events])
            for file in root.glob("*.jsonl"):
                self.assertNotIn(b"private text", file.read_bytes())
                self.assertNotIn(token.encode(), file.read_bytes())
        self.assertFalse(path.exists() or provider.live)
