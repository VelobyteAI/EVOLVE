import asyncio
import json
from pathlib import Path

from ..library.data import fields, integer, reference, require
from ..runtime import installation, network
from ..runtime.group import Group
from ..runtime.planning import capabilities
from ..runtime.remote import process
from ..runtime.wire import MAX_GROUP_DEPTH
from ..vendor.examples import DEFAULT
from .config import points, validate_choices
from .program import provider, provider_args


def add_commands(cmds):
    p = cmds.add_parser("worker", help="serve an operator-controlled callable over mutual TLS")
    provider_args(p)
    p.add_argument("--listen", required=True)
    p.add_argument("--port", type=int, required=True)
    for name in ("ca", "cert", "key"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--peer", help="optional coordinator certificate digest")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--max-requests", type=int, default=65536)
    p.set_defaults(callback=lambda args, _: asyncio.run(serve(args)))


async def serve(args):
    settings = network.context(args.ca, args.cert, args.key, server=True)
    if args.peer:
        reference(args.peer)
    port = integer(args.port, minimum=1, maximum=65535)
    service = network.Listener(
        provider(args), timeout=args.timeout, maximum=args.max_requests, pin=args.peer
    )
    async with service.listen(args.listen, port, settings) as listener:
        print(
            json.dumps(dict(listening=args.listen, port=port, contract=service.provider.contract.id)),
            flush=True,
        )
        await listener.serve_forever()


def validate(nodes, seen, depth=0):
    require(
        depth <= MAX_GROUP_DEPTH and type(nodes) is list and 1 <= len(nodes) <= 4096, "Invalid worker tree"
    )
    count = 0
    for item in nodes:
        if type(item) is list:
            require(all(type(opt) is str for opt in item), "Expected local worker arguments")
            count += 1
        elif type(item) is dict and "members" in item:
            fields(item, ("members",), ("choices", "snapshot", "lock"))
            if "choices" in item:
                validate_choices(item["choices"], 256)
            if "lock" in item:
                require(
                    "choices" in item
                    and type(item["lock"]) is list
                    and all(type(k) is str and "." in k for k in item["lock"]),
                    "Supply component locks with choices",
                )
            count += validate(item["members"], seen, depth + 1)
        else:
            address = network.endpoint(item)
            require(address not in seen, "Repeated worker endpoint")
            seen.add(address)
            count += 1
        require(count <= 4096, "Worker tree too large")
    return count


async def workers(args, resources, catalog, controller):
    require(args.replicas == 1 and not args.capture, "Use one command per worker")
    require(
        not any(
            (
                args.provider,
                args.parameters,
                args.model != DEFAULT,
                args.device,
                args.memory_directory,
                getattr(args, "checkpoint", None),
                args.drafter,
                args.draft_model,
                args.width is not None,
                args.capacity is not None,
                args.context is not None,
                args.cache,
                args.revision,
                args.draft_revision,
                args.allow_download,
                args.draft_device != "cpu",
            )
        ),
        "Declare all model options in --workers",
    )
    require(args.workers.stat().st_size <= 2**20, "Worker file exceeds 1 MiB")
    launches = json.loads(args.workers.read_bytes())
    validate(launches, set())
    if args.restore:
        catalog = installation.library_at(args.install, args.restore)
    limit = asyncio.Semaphore(16)

    args.worker_axes = {}

    async def build(item, path):
        if type(item) is dict and "members" in item:
            require(item.get("snapshot", catalog.id) == catalog.id, "Stale worker plan")
            members = await assemble(item["members"], path)
            context = capabilities(members)
            options = ()
            if "choices" in item:
                options = points(
                    catalog, item["choices"], getattr(args, "max_plans", 256), context, item.get("lock", [])
                )
                require(
                    len(options) == 1 or getattr(args, "config", None) or args.restore or args.plan,
                    "Supply --config for group search",
                )
            group = Group(catalog, members, options[0] if options else None, controller=controller)
            args.worker_axes[path] = (options or (group.selection.plan,), context)
            return group
        async with limit:
            cm = process(*item) if type(item) is list else network.connection(item, args.workers.parent)
            return await resources.enter_async_context(cm)

    async def assemble(items, path=()):
        results = await asyncio.gather(
            *(build(row, (*path, index)) for index, row in enumerate(items)), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
        return results

    return await assemble(launches)
