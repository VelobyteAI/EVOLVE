"""Real loopback and process boundaries, with no API calls outside the host."""

import asyncio
import socket
import unittest
from importlib.util import find_spec

from tests.fixture import controller
from verified_serving.library import Catalog
from verified_serving.protocol.codec import Bytes
from verified_serving.protocol.service import Text
from verified_serving.runtime.fleet import Fleet, capabilities, default_plan
from verified_serving.runtime.remote import process


@unittest.skipUnless(
    all(find_spec(name) for name in ("openai", "httpx", "uvicorn")), "Install the integration extra"
)
class Loopback(unittest.TestCase):
    def test_openai_client_through_two_processes(self):
        import httpx
        import uvicorn
        from openai import AsyncOpenAI

        async def query(client):
            messages = [dict(role="user", content="Repeat this phrase. Repeat this phrase.")]
            args = dict(model="example", messages=messages, max_completion_tokens=8, temperature=0)
            baseline = await client.chat.completions.create(**args)
            expected = baseline.choices[0].message.content

            async def trial(i):
                if i % 2:
                    reply = await client.chat.completions.create(**args)
                    return reply.choices[0].message.content, reply.usage.completion_tokens
                stream = await client.chat.completions.create(
                    **args, stream=True, stream_options={"include_usage": True}
                )
                chunks = [part async for part in stream]
                self.assertEqual(chunks[-2].choices[0].finish_reason, "length")
                return (
                    "".join(chunk.choices[0].delta.content or "" for chunk in chunks if chunk.choices),
                    chunks[-1].usage.completion_tokens,
                )

            values = await asyncio.gather(*(trial(i) for i in range(32)))
            self.assertEqual(values, [(expected, 8)] * 32)

        async def run(sock):
            lib = Catalog.bundled()
            async with (
                controller() as policy,
                process("--capacity", "4", "--drafter", "ngram") as a,
                process("--capacity", "8") as b,
            ):
                providers = [a, b]
                plan = default_plan(
                    lib, context=capabilities(providers, private=True), migrate=True, reuse=True
                )
                async with Fleet(lib, providers, plan, private=True, controller=policy) as fleet:
                    app = Text(fleet, Bytes(), "example")
                    config = uvicorn.Config(app, log_level="error", http="h11", ws="none", lifespan="on")
                    server = uvicorn.Server(config)
                    task = asyncio.create_task(server.serve(sockets=[sock]))
                    try:
                        async with asyncio.timeout(60):
                            while not server.started:
                                if task.done():
                                    await task
                                    self.fail("Server stopped before startup")
                                await asyncio.sleep(0.01)
                            url = f"http://127.0.0.1:{sock.getsockname()[1]}/v1"
                            session = httpx.AsyncClient(trust_env=False)
                            async with AsyncOpenAI(
                                api_key="local",
                                base_url=url,
                                http_client=session,
                                max_retries=0,
                                timeout=30,
                            ) as client:
                                self.assertEqual((await client.models.list()).data[0].id, "example")
                                await query(client)
                    finally:
                        server.should_exit = True
                        await asyncio.wait_for(task, 10)
                    self.assertEqual(fleet.metrics["prefix_hits"], 32)
                    self.assertEqual(fleet.metrics["transfers"], 33)
                    self.assertEqual(fleet.metrics["retired"], 33)
                    self.assertEqual(await a.barrier(), 0)
                    self.assertEqual(await b.barrier(), 0)
                    if policy:
                        self.assertGreater(policy.checked, 33)
                        print("loopback policy checks", policy.checked)
                    print("loopback", dict(fleet.metrics))

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            asyncio.run(run(sock))
