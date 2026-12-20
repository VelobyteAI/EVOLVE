"""Optional independent control checks over a persistent local Rattle process."""

import asyncio
from pathlib import Path

from ..library.data import digest, integer, require


def line(*columns):
    require(len(columns) <= 9, "Invalid controller opcode")
    words = (integer(n, minimum=0, maximum=2**64 - 1) for n in columns)
    return (" ".join(map(str, words)) + " 0" * (9 - len(columns)) + "\n").encode("ascii")


def ticket_fields(ticket):
    return (ticket.request, ticket.owner, ticket.epoch, ticket.offset)


class Rattle:
    """The pilot validates concrete decisions. The opaque model never enters this process."""

    def __init__(self, path, *, timeout=10):
        self.path = Path(path).resolve(strict=True)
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
        require(not self.process and digest(self.path.read_bytes()) == self.id, "Controller changed")
        self.process = await asyncio.create_subprocess_exec(
            str(self.path), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
        )
        return self

    async def __aexit__(self, *_):
        self.process.stdin.close()
        try:
            await asyncio.wait_for(self.process.wait(), self.timeout)
        except TimeoutError:
            self.process.kill()
            await self.process.wait()

    async def check(self, decisions):
        """One request per batch. A failed stream cannot be reused."""
        async with self.lock:
            p = self.process
            require(self.ready, "Rattle controller unavailable")
            try:
                async with asyncio.timeout(self.timeout):
                    for start in range(0, len(decisions), 128):
                        block = decisions[start : start + 128]
                        p.stdin.write(b"".join(line(*args) for args, _ in block))
                        await p.stdin.drain()
                        for _, expected in block:
                            result = await p.stdout.readline()
                            require(
                                result == f"{int(expected)}\n".encode("ascii"), "Rattle policy disagreement"
                            )
                            self.checked += 1
            except BaseException:
                self.failed = True
                if p.returncode is None:
                    try:
                        p.kill()
                    except ProcessLookupError:
                        pass
                raise

    @staticmethod
    def admission(item, context):
        return [((4, *item.admission), 1), ((7, len(item.prompt), item.limit, context), 1)]

    async def grant(self, requests, rows, chunk, quantum, spec):
        decisions = [((8, len(rows), spec.capacity), 1)]
        for item, row in zip(requests, rows, strict=True):
            if row.ticket.offset == 0:
                decisions.extend(self.admission(item, spec.context))
            if row.prompt:
                decisions.append(((1, len(item.prompt) - row.ticket.offset, chunk), len(row.prompt)))
            else:
                decisions.append(((1, item.limit - item.generated, quantum), row.grant))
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

    async def authorize(self, rows, results, deltas, context):
        decisions = []
        for row, result, count in zip(rows, results, deltas, strict=True):
            decisions.append(((3, *ticket_fields(row.ticket), *ticket_fields(result.ticket)), 1))
            fresh = result.state is not None and result.state is not row.state
            past_stop = not row.stop.isdisjoint(result.tokens[:-1])
            decisions.append(
                ((9, len(row.prompt), row.grant, len(result.tokens), int(fresh), int(past_stop)), 1)
            )
            bound = row.grant or len(row.prompt)
            decisions.append(((2, row.ticket.offset, count, bound, context), row.ticket.offset + count))
        await self.check(decisions)
