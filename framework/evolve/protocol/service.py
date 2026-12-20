import json
import time
from uuid import uuid4

from ..library.data import require
from ..observation import probes
from ..runtime.completion import complete
from ..runtime.http import Application, body, disconnect_guard, json_reply, start, write
from ..runtime.request import Busy, ServingError
from .input import Stops, parse

PATHS = {"/v1/completions": False, "/v1/chat/completions": True}


def error(reason, kind="invalid_request_error"):
    return dict(error=dict(message=reason, type=kind, code=None, param=None))


async def event(send, message):
    await write(send, b"data: " + json.dumps(message).encode() + b"\n\n", more=True)


class Text:
    def __init__(self, fleet, codec, model=None, *, default_max_tokens=512):
        self.default_max_tokens = default_max_tokens
        self.fleet = fleet
        self.codec = codec
        self.model = model or fleet.contract.model
        require(type(self.model) is str and 0 < len(self.model) <= 256, "Invalid model name")
        self.token_app = Application(fleet)
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.token_app(scope, receive, send)
        path = scope["path"]
        if scope["method"] == "GET" and path == "/v1/models":
            record = dict(id=self.model, object="model", created=0, owned_by="local")
            return await json_reply(send, 200, dict(object="list", data=[record]))
        if path not in PATHS or scope["method"] != "POST":
            return await self.token_app(scope, receive, send)
        if not self.fleet.ready:
            return await json_reply(send, 503, error("Unavailable", "server_error"))
        if self.active >= self.fleet.max_requests:
            return await json_reply(send, 429, error("Request capacity exhausted", "rate_limit_error"))
        self.active += 1
        try:
            await self.handle(PATHS[path], receive, send)
        except ConnectionError:
            return
        finally:
            self.active -= 1

    async def handle(self, chat, receive, send):
        try:
            req = parse(await body(receive), self.model, chat)
            vocab = getattr(self.codec, "count", self.fleet.contract.vocabulary)
            if not req.chat and type(req.prompt) is list:
                require(all(x < vocab for x in req.prompt), "Unmapped prompt ID")
                prompt = tuple(req.prompt)
            else:
                prompt = await complete(self.codec.encode, req.prompt, req.chat)
            require(all(x < vocab for x in req.token_stops), "Unmapped stop ID")
            stops = req.token_stops if req.ignore_eos else (*req.token_stops, *self.codec.eos)
            limit = req.limit or min(self.default_max_tokens, self.fleet.contract.context - len(prompt))
            stream = self.fleet.submit(prompt, limit=limit, stop=stops)
        except ValueError as exc:
            return await json_reply(send, 400, error(str(exc)))
        except Busy:
            return await json_reply(
                send, 429 if self.fleet.ready else 503, error("Unavailable", "server_error")
            )
        async with stream, disconnect_guard(receive, stream):
            reply = Reply(self.model, req, len(prompt))
            await reply.respond(self.codec.stream(), stream, send)


class Reply:
    def __init__(self, model, req, prompt_tokens):
        self.model = model
        self.req = req
        self.key = ("chatcmpl-" if req.chat else "cmpl-") + uuid4().hex
        self.created = int(time.time())
        self.stops = Stops(req.stops)
        self.prompt_tokens = prompt_tokens
        self.count = 0
        self.pieces = []

    def format(self, text="", *, begin=False, finish=None, usage_only=False):
        req = self.req
        choice = dict(index=0, finish_reason=finish, logprobs=None)
        kind = "text_completion"
        if req.chat:
            if req.stream:
                kind = "chat.completion.chunk"
                choice["delta"] = {} if finish else {"content": text}
                if begin:
                    choice["delta"]["role"] = "assistant"
            else:
                kind = "chat.completion"
                choice["message"] = dict(role="assistant", content=text)
        else:
            choice["text"] = text
        doc = dict(
            id=self.key,
            object=kind,
            created=self.created,
            model=self.model,
            choices=[] if usage_only else [choice],
        )
        if usage_only or not req.stream:
            doc["usage"] = dict(
                prompt_tokens=self.prompt_tokens,
                completion_tokens=self.count,
                total_tokens=self.count + self.prompt_tokens,
            )
        elif req.usage:
            doc["usage"] = None
        return doc

    async def emit(self, send, piece):
        if piece:
            if self.req.stream:
                await event(send, self.format(piece))
            else:
                self.pieces.append(piece)

    async def respond(self, decode, stream, send):
        if self.req.stream:
            stream.link_steps = probes.active
            await start(send, 200, b"text/event-stream")
            if self.req.chat:
                await event(send, self.format(begin=True))
        try:
            async for token in stream:
                self.count += 1
                begin = probes.now()
                await self.emit(send, self.stops.push(decode(token)))
                if self.req.stream:
                    probes.mark(5, begin, stream.id, step=stream.step)
                if self.stops.hit:
                    stream.cancel()
                    break
            if not self.stops.hit:
                if stream.result.reason == "cancelled":
                    raise ServingError("Cancelled")
                await self.emit(send, self.stops.push(decode(None), final=True))
            reason = "stop" if self.stops.hit else stream.result.reason
            if not self.req.stream:
                return await json_reply(send, 200, self.format("".join(self.pieces), finish=reason))
            await event(send, self.format(finish=reason))
            if self.req.usage:
                await event(send, self.format(usage_only=True))
        except (ValueError, RuntimeError):
            failure = error("Generation or text decoding failed", "server_error")
            if not self.req.stream:
                return await json_reply(send, 500, failure)
            await event(send, failure)
        await write(send, b"data: [DONE]\n\n")
