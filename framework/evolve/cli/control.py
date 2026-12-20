import asyncio
import json
import os
import socket
import stat
from contextlib import asynccontextmanager
from pathlib import Path

from ..library.data import canonical, parse, require

LIMIT = 2**22


def add_commands(cmds):
    p = cmds.add_parser("control", help="inspect or switch a running EVOLVE deployment")
    p.add_argument("--socket", required=True, type=Path)
    modes = p.add_subparsers(dest="action", required=True)
    for name in ("status", "stats"):
        modes.add_parser(name)
    plans = modes.add_parser("plans")
    plans.add_argument("--offset", type=int, default=0)
    plans.add_argument("--limit", type=int, default=16)
    for name in ("sleep", "wake"):
        handoff = modes.add_parser(name)
        handoff.add_argument("--expected", required=True)
        if name == "sleep":
            handoff.add_argument("--minimum-bytes", type=int, required=True)
    apply = modes.add_parser("activate")
    apply.add_argument("plan")
    apply.add_argument("--expected", required=True)
    p.set_defaults(callback=command)


def command(args, catalog):
    message = dict(action=args.action)
    if args.action in ("sleep", "wake"):
        message["expected"] = args.expected
        if args.action == "sleep":
            message["minimum_bytes"] = args.minimum_bytes
    if args.action == "activate":
        message.update(plan=args.plan, expected=args.expected)
    if args.action == "plans":
        message.update(offset=args.offset, limit=args.limit)
    return asyncio.run(exchange(args.socket, message))


def private_directory(path):
    directory = path.parent
    info = directory.lstat()
    require(
        stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
        "The control socket needs a private directory owned by the operator (mode 0700)",
    )


async def exchange(path, message):
    private_directory(path)
    async with asyncio.timeout(1800 if message.get("action") in ("sleep", "wake") else 10):
        reader, writer = await asyncio.open_unix_connection(path, limit=LIMIT)
        try:
            writer.write(canonical(message) + b"\n")
            await writer.drain()
            data = await reader.readline()
        finally:
            writer.close()
            await writer.wait_closed()
    result = json.loads(data)
    require("error" not in result, result.get("error", "Invalid response"))
    return result


async def handle(control, reader, writer):
    try:
        async with asyncio.timeout(5):
            line = await reader.readline()
        try:
            require(line.endswith(b"\n"), "Truncated command")
            message = parse(line)
            require(type(message) is dict, "Expected a control message")
            result = await control.dispatch(message)
            response = canonical(result)
            require(len(response) <= LIMIT, "Use a smaller page")
        except (ValueError, TypeError, RuntimeError) as e:
            response = canonical(dict(error=str(e)))
        async with asyncio.timeout(5):
            writer.write(response + b"\n")
            await writer.drain()
    except (OSError, TimeoutError):
        pass
    finally:
        writer.close()


@asynccontextmanager
async def listen(control, path):
    if not path:
        yield
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_directory(path)
    active = set()

    def accept(reader, writer):
        if len(active) >= 32:
            writer.close()
            return
        task = asyncio.create_task(handle(control, reader, writer))
        active.add(task)
        task.add_done_callback(active.discard)

    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(os.fspath(path))
        entry = path.lstat()
        try:
            path.chmod(0o600)
            server = await asyncio.start_unix_server(accept, sock=listener, limit=4096, backlog=16)
            async with server:
                yield
        finally:
            for task in tuple(active):
                task.cancel()
            await asyncio.gather(*active, return_exceptions=True)
            try:
                now = path.lstat()
                if (entry.st_ino, entry.st_dev) == (now.st_ino, now.st_dev):
                    path.unlink()
            except FileNotFoundError:
                pass
