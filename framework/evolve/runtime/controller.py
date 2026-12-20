import asyncio
import struct
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ..library.data import digest, integer, require


def line(*columns):
    require(len(columns) <= 9, "Invalid controller opcode")
    words = (integer(n, minimum=0, maximum=2**64 - 1) for n in columns)
    return struct.pack("<9Q", *words, *([0] * (9 - len(columns))))


def ticket_fields(ticket):
    return (ticket.request, ticket.owner, ticket.epoch, ticket.offset)


def resolve(args):
    import json

    from ..formal.rattle import REVISION
    from ..library.data import reference

    if args.controller:
        controller = Rattle(args.controller)
        require(
            args.controller_id and reference(args.controller_id) == controller.id,
            "Supply the approved digest for the controller",
        )
        return controller
    require(not args.controller_id, "Expected a controller path")
    root = Path(__file__).resolve().parents[1] / "native"
    if root.exists():
        kit = (root / "kit.json").read_bytes()
        certificate = json.loads((root / "release.json").read_bytes())
        require(digest(kit) == reference(certificate["kit"]), "Changed proof kit")
        record = json.loads(kit)
        require(record["revision"] == REVISION, "Different compiler revision")
        controller = Rattle(root / "controller")
        require(
            record["controller"] == controller.id == certificate["controller"], "Controller digest mismatch"
        )
        return controller
    require(
        args.command != "serve" or args.check_config,
        "Install the native EVOLVE server wheel or supply a pinned Rattle controller",
    )
    return None


class Rattle:
    def __init__(self, path, *, timeout=10):
        self.path = Path(path).resolve(strict=True)
        require(self.path.is_file() and self.path.stat().st_size <= 16 << 20, "Invalid controller artifact")
        self.id = digest(self.path.read_bytes())
        self.timeout = timeout
        self.lock = asyncio.Lock()
        self.process = None
        self.checked = 0
        self.failed = False

    @property
    def ready(self):
        return (
            not self.failed
            and self.process is not None
            and self.process.returncode is None
            and not self.process.stdin.is_closing()
        )

    async def __aenter__(self):
        payload = self.path.read_bytes()
        require(not self.process and digest(payload) == self.id, "Controller changed")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "controller"
            path.write_bytes(payload)
            path.chmod(0o500)
            self.process = await asyncio.create_subprocess_exec(
                str(path), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, env={}
            )
        return self

    async def __aexit__(self, *_):
        self.process.stdin.close()
        try:
            await asyncio.wait_for(self.process.wait(), self.timeout)
        except TimeoutError:
            self.process.kill()
            await self.process.wait()

    async def _exchange(self, requests):
        async with self.lock:
            p = self.process
            require(self.ready, "Rattle controller unavailable")
            try:
                replies = []
                async with asyncio.timeout(self.timeout):
                    for start in range(0, len(requests), 16):
                        batch = requests[start : start + 16]
                        p.stdin.write(b"".join(request for request, _ in batch))
                        await p.stdin.drain()
                        for _, expected in batch:
                            size = len(expected)
                            raw = await p.stdout.readexactly(8 * size)
                            result = struct.unpack(f"<{size}Q", raw)
                            require(result == expected, "Rattle policy disagreement")
                            replies.append(result)
                            self.checked += 1
                return replies
            except BaseException:
                self.failed = True
                if p.returncode is None:
                    try:
                        p.kill()
                    except ProcessLookupError:
                        pass
                raise

    async def check(self, decisions):
        await self._exchange([(line(*words), (int(expected),)) for words, expected in decisions])

    @staticmethod
    def admission(item, context):
        return [((4, *item.admission), 1), ((7, len(item.prompt), item.limit, context), 1)]

    async def grant(self, requests, rows, chunk, quantum, spec):
        decisions = [((8, len(rows), spec.capacity), 1)]
        for item, row in zip(requests, rows, strict=True):
            if row.ticket.offset == 0:
                decisions.extend(self.admission(item, spec.context))
            if row.prompt:
                budget = item.assignment.chunk if item.assignment else chunk
                if item.assignment and "@program" in item.assignment.plan.parameters("prefill"):
                    budget = len(row.prompt)
                decisions.append(((1, len(item.prompt) - row.ticket.offset, budget), len(row.prompt)))
            else:
                budget = item.assignment.quantum if item.assignment else quantum
                if item.assignment and "@program" in item.assignment.plan.parameters("decode"):
                    budget = row.grant
                decisions.append(((1, item.limit - item.generated, budget), row.grant))
        await self.check(decisions)

    async def restored(self, expected, versions):
        def words(version):
            raw = digest(version.encode())[7:]
            return [int(raw[i : i + 16], 16) for i in range(0, 64, 16)]

        reference = words(expected)
        await self.check(
            [
                ((6, 1, 1, 1, x, y), 1)
                for version in versions
                for x, y in zip(reference, words(version), strict=True)
            ]
        )

    async def authorize(self, rows, results, deltas, contract):
        packets = []
        for row, result, count in zip(rows, results, deltas, strict=True):
            header = line(11, *ticket_fields(row.ticket), *ticket_fields(result.ticket))
            fresh = result.state is not None and result.state is not row.state
            past_stop = not row.stop.isdisjoint(result.tokens[:-1])
            size = integer(len(result.tokens), minimum=0, maximum=256)
            stops = tuple(sorted(row.stop)) if size > 1 else ()
            meta = line(
                len(row.prompt),
                row.grant,
                contract.context,
                contract.vocabulary,
                int(fresh),
                int(past_stop),
                size,
                integer(len(stops), minimum=0, maximum=65536),
            )
            payload = struct.pack(f"<{size + len(stops)}Q", *result.tokens, *stops)
            expected = (row.ticket.offset + count, *result.tokens)
            packets.append((header + meta + payload, expected))
        delivered = await self._exchange(packets)
        approved = tuple(
            replace(result, tokens=reply[1:]) for result, reply in zip(results, delivered, strict=True)
        )
        progress = tuple(reply[0] - row.ticket.offset for row, reply in zip(rows, delivered, strict=True))
        return approved, progress
