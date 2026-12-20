import hmac
import ipaddress
import json
import os
import sys

from ..library.data import integer, require
from ..runtime.http import Application, json_reply


def arguments(parser):
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--token-env", help="environment variable containing the API bearer token")
    parser.add_argument("--default-max-tokens", type=int, default=512)
    parser.add_argument(
        "--tokenizer", help="enable text completions with a local tokenizer directory or 'bytes'"
    )
    parser.add_argument(
        "--allow-padded-vocabulary",
        action="store_true",
        help="permit unused trailing output IDs, refuse them during text generation",
    )
    parser.add_argument("--served-name", help="model ID accepted by the text endpoints")


def binding(args, spec):
    if args.command != "serve":
        return None, None
    require(args.tokenizer or args.served_name is None, "--served-name requires a tokenizer")
    require(
        not args.allow_padded_vocabulary or (args.tokenizer and args.tokenizer != "bytes"),
        "Select a local tokenizer for a padded model",
    )
    if not args.tokenizer:
        return None, None
    from ..protocol.codec import select

    codec = select(args.tokenizer, spec, allow_padding=args.allow_padded_vocabulary)
    return codec, dict(
        codec=codec.id,
        model=args.served_name or spec.model,
        protocol="greedy-text.v1",
        default_max_tokens=integer(args.default_max_tokens, minimum=1, maximum=2**24),
    )


def protect(app, host, token_env):
    if not token_env:
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        require(local, "Network listeners require --token-env and TLS termination at your ingress")
        return app
    token = os.environ.get(token_env, "")
    require(
        token.isascii() and token.isprintable() and len(token) >= 32 and " " not in token,
        "Supply a long random API token via the configured environment variable",
    )
    expected = b"Bearer " + token.encode("ascii")

    async def secured(scope, receive, send):
        if scope["type"] == "http":
            values = [val for key, val in scope.get("headers", []) if key.lower() == b"authorization"]
            if len(values) != 1 or not hmac.compare_digest(values[0], expected):
                return await json_reply(send, 401, {"error": "Unauthorized"})
        await app(scope, receive, send)

    return secured


def lifecycle(app, monitoring, profile=None):
    async def serve_with_observations(scope, receive, send):
        if scope["type"] != "lifespan":
            return await app(scope, receive, send)
        closing = None

        async def notify(message):
            nonlocal closing
            if message["type"] == "lifespan.shutdown.complete":
                closing = message
            else:
                await send(message)

        async with monitoring:
            await app(scope, receive, notify)
        if profile:
            profile.close()
            profile.trace.close()
        if closing:
            await send(closing)

    return serve_with_observations


async def serve(args, fleet, pin, codec, frontend, monitoring):
    import uvicorn

    from ..protocol.service import Text

    app = (
        Text(fleet, codec, frontend["model"], default_max_tokens=args.default_max_tokens)
        if codec
        else Application(fleet)
    )
    from .profiling import administrator

    profile = getattr(args, "profile", None)
    if profile:
        profile.trace.plans(
            fleet.control.authorized if fleet.control else {fleet.current.id: fleet.current}
        )
    app = lifecycle(administrator(args, protect(app, args.host, args.token_env)), monitoring, profile)
    config = uvicorn.Config(
        app,
        host=args.host,
        proxy_headers=False,
        ws="none",
        access_log=False,
        port=integer(args.port, minimum=1, maximum=65535),
    )
    print(
        json.dumps(dict(installation=pin, plan=fleet.plan.id, frontend=frontend)),
        file=sys.stderr,
        flush=True,
    )
    from .control import listen

    async with fleet, listen(fleet.control, getattr(args, "control_socket", None)):
        await uvicorn.Server(config).serve()
