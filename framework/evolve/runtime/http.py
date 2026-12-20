import asyncio
import json
from contextlib import asynccontextmanager

from ..library.data import Invalid, fields, parse, require
from ..observation import probes
from .request import Busy, ServingError


async def start(send, status, mime=b"application/json"):
    headers = [(b"content-type", mime), (b"cache-control", b"no-store")]
    await send(dict(type="http.response.start", status=status, headers=headers))


async def write(send, payload, *, more=False):
    await send(dict(type="http.response.body", body=payload, more_body=more))


async def json_reply(send, status, value):
    await start(send, status)
    await write(send, json.dumps(value).encode())


async def body(receive):
    buf = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise ConnectionError("Client disconnected")
        buf.extend(message.get("body", b""))
        require(len(buf) <= 65536, "Request too large")
        if not message.get("more_body"):
            break
    return bytes(buf)


async def _body(receive):
    data = parse(await body(receive))
    fields(data, ("tokens", "max_tokens"), ("stop", "stream"))
    require(
        type(data["tokens"]) is list and type(data.get("stop", [])) is list, "Supply lists of token IDs"
    )
    require(type(data.get("stream", False)) is bool, "Expected stream to be a Boolean")
    return data


async def _disconnected(receive, stream):
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            stream.cancel()
            return


@asynccontextmanager
async def disconnect_guard(receive, stream):
    watcher = asyncio.create_task(_disconnected(receive, stream))
    try:
        yield
    finally:
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)


async def _respond(stream, streaming, send):
    if streaming:
        stream.link_steps = probes.active
        await start(send, 200, b"text/event-stream")
        try:
            async for token in stream:
                begin = probes.now()
                event = json.dumps(dict(token=token))
                await write(send, f"data: {event}\n\n".encode(), more=True)
                probes.mark(5, begin, stream.id, step=stream.step)
            last = dict(finish_reason=stream.result.reason)
        except ServingError:
            last = dict(finish_reason="error")
        await write(send, f"data: {json.dumps(last)}\n\ndata: [DONE]\n\n".encode())
    else:
        try:
            result = [token async for token in stream]
        except ServingError:
            return await json_reply(send, 500, dict(error="Provider execution failed"))
        await json_reply(send, 200, dict(tokens=result, finish_reason=stream.result.reason))


class Application:
    def __init__(self, fleet):
        self.fleet = fleet

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self._lifecycle(receive, send)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close"})
            return
        path, method = scope["path"], scope["method"]
        if method == "GET" and path == "/ready":
            ready = self.fleet.ready
            return await json_reply(
                send,
                200 if ready else 503,
                dict(
                    ready=ready,
                    model=self.fleet.contract.model,
                    plan=self.fleet.current.id,
                ),
            )
        if path != "/v1/generate" or method != "POST":
            return await json_reply(send, 404, dict(error="Unknown operation"))
        try:
            data = await _body(receive)
            stream = self.fleet.submit(data["tokens"], limit=data["max_tokens"], stop=data.get("stop", []))
        except Invalid as err:
            return await json_reply(send, 400, dict(error=str(err)))
        except Busy:
            status = 429 if self.fleet.ready else 503
            return await json_reply(send, status, dict(error="Unavailable"))
        except ConnectionError:
            return
        async with stream, disconnect_guard(receive, stream):
            await _respond(stream, data.get("stream", False), send)

    async def _lifecycle(self, receive, send):
        while True:
            event = await receive()
            if event["type"] == "lifespan.startup":
                await send(dict(type="lifespan.startup.complete"))
            elif event["type"] == "lifespan.shutdown":
                await self.fleet.close()
                await send(dict(type="lifespan.shutdown.complete"))
                return
