import hmac
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from ..library.data import require
from ..observation.extraction import Extraction
from ..observation.recording import Recorder
from ..runtime.http import json_reply
from ..toolchains.providers.catalogue import observers


def add_commands(cmds):
    cmd = cmds.add_parser("profilers", help="inspect provider names, metrics, methods and availability")
    cmd.set_defaults(callback=lambda *_: observers().describe())


def options(parser):
    parser.add_argument(
        "--extract", default="", help="comma-separated observation providers from evolve profilers"
    )
    parser.add_argument("--trace-dir", type=Path)
    parser.add_argument("--trace-mib", type=int, default=64, help="local rollover limit per trace file")
    parser.add_argument(
        "--profile-token-env", help="separate administrator bearer, start with the window closed"
    )


def select(args):
    names = args.extract.split(",") if args.extract else []
    chosen = list(observers().select(names)) if names else []
    wrappers = [(name, row["wrap"]) for name, row in chosen if row["wrap"]]
    require(len(wrappers) <= 1, "Select only one launch profiler")
    return chosen, wrappers


def directory(args):
    return args.trace_dir or Path(os.environ.get("EVOLVE_HOME", Path.home() / ".evolve")) / "traces"


def relaunch(args, argv):
    if not getattr(args, "extract", "") or getattr(args, "check_config", False):
        return None
    chosen, wrappers = select(args)
    if not wrappers or os.environ.get("EVOLVE_TOOL_RUN"):
        return None
    name, wrap = wrappers[0]
    from uuid import uuid4

    root = directory(args).resolve() / uuid4().hex
    root.mkdir(mode=0o700, parents=True)
    env = dict(os.environ, EVOLVE_TOOL_RUN=name, EVOLVE_TOOL_DIRECTORY=str(root))
    command = wrap(root, [sys.executable, "-m", "evolve", *argv])
    print(json.dumps(dict(provider=name, artifacts=str(root))), file=sys.stderr, flush=True)
    with (root / "profiler.log").open("x") as log:
        status = subprocess.run(command, env=env, stdout=log, check=False).returncode
    if status == 0 and args.command == "benchmark":
        check = dict(chosen)[name]["verify"]
        if check:
            check(root)
        print((root / "benchmark.json").read_text(), end="")
    return status


def display(args, result):
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    root = getattr(args, "profiler_root", None)
    if root and args.command == "benchmark":
        with (root / "benchmark.json").open("x") as stream:
            print(payload, file=stream)
    else:
        print(payload)


@contextmanager
def capture(args):
    if args.command not in ("serve", "benchmark") or args.check_config:
        yield
        return
    chosen, wrappers = select(args)
    if wrappers:
        require(
            os.environ.get("EVOLVE_TOOL_RUN") == wrappers[0][0], "Start the selected profiler from evolve"
        )
    root = Path(os.environ["EVOLVE_TOOL_DIRECTORY"]) if wrappers else directory(args)
    require(args.command == "serve" or not args.profile_token_env, "Administrator windows require serve")
    if wrappers:
        args.profiler_root = root
    with Recorder(root, args.trace_mib) as trace:
        profile = Extraction(trace, chosen)
        args.profile = profile
        print(json.dumps(dict(trace=str(trace.root))), file=sys.stderr, flush=True)
        try:
            if chosen and not args.profile_token_env:
                profile.start()
            yield
        finally:
            profile.close()
            if args.command == "benchmark" and chosen:
                trace.close()
                trace.dump()


def administrator(args, app):
    if not getattr(args, "profile_token_env", None):
        return app
    token = os.environ.get(args.profile_token_env, "")
    require(
        token.isascii() and token.isprintable() and len(token) >= 32 and " " not in token,
        "A dedicated profile bearer is required",
    )
    require(
        not args.token_env or token != os.environ.get(args.token_env),
        "Use different service and profile tokens",
    )
    expected = b"Bearer " + token.encode()

    async def serve(scope, receive, send):
        prefix = "/admin/profile/"
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith(prefix):
            return await app(scope, receive, send)
        headers = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
        if len(headers) != 1 or not hmac.compare_digest(headers[0], expected):
            return await json_reply(send, 401, dict(error="Unauthorized"))
        if scope["method"] != "POST" or scope.get("query_string"):
            return await json_reply(send, 400, dict(error="POST without query parameters"))
        op = path[len(prefix) :]
        if op not in ("start", "stop", "dump"):
            return await json_reply(send, 404, dict(error="Unknown operation"))
        try:
            result = await args.profile.command(op)
        except (OSError, RuntimeError, ValueError):
            return await json_reply(send, 409, dict(error="Window operation unavailable"))
        return await json_reply(send, 200, result)

    return serve
