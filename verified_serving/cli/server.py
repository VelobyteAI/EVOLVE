"""Expose a selected deployment through a loopback ASGI listener."""

import json
import sys

from ..library.data import integer, require
from ..runtime.http import Application


def arguments(parser):
    parser.add_argument("--port", type=int, default=8080)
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
    return codec, dict(codec=codec.id, model=args.served_name or spec.model, protocol="greedy-text.v1")


async def serve(args, fleet, pin, codec, frontend):
    import uvicorn

    from ..protocol.service import Text

    app = Text(fleet, codec, frontend["model"]) if codec else Application(fleet)
    config = uvicorn.Config(app, host="127.0.0.1", port=integer(args.port, minimum=1, maximum=65535))
    print(
        json.dumps(dict(installation=pin, plan=fleet.plan.id, frontend=frontend)),
        file=sys.stderr,
        flush=True,
    )
    async with fleet:
        await uvicorn.Server(config).serve()
