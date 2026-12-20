import asyncio
import json
import struct
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ..formal.program import Witness, emit, source_id
from ..formal.rattle import REVISION
from ..library.data import digest, identity, integer, reference, require


def available(controller, family):
    return all(
        call.algorithm is None
        or (isinstance(controller, Programs) and call.algorithm.id in controller.channels)
        for call in family.calls
    )


def authorize(bundle, plan, catalog):
    for choice in plan.choices:
        family = catalog.family(choice.entry)
        for call in family.calls:
            if call.algorithm:
                require(bundle is not None, "A checked program bundle is required for this plan")
                bundle.authorize(call.algorithm)


class Channel:
    def __init__(self, path):
        self.path = path
        self.lock = asyncio.Lock()
        self.process = None
        self.failed = False
        self.used = 0

    @property
    def ready(self):
        return not self.failed and (self.process is None or self.process.returncode is None)

    async def close(self):
        if self.process is not None:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 3)
            except TimeoutError:
                self.process.kill()
                await self.process.wait()

    async def decide(self, requests):
        async with self.lock:
            require(self.ready, "Rattle program unavailable")
            try:
                async with asyncio.timeout(5):
                    if self.process is None:
                        self.process = await asyncio.create_subprocess_exec(
                            str(self.path),
                            stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.PIPE,
                            env={},
                        )
                    replies = []
                    for start in range(0, len(requests), 64):
                        batch = requests[start : start + 64]
                        for words in batch:
                            self.process.stdin.write(struct.pack(f"<{len(words)}Q", *words))
                        await self.process.stdin.drain()
                        raw = await self.process.stdout.readexactly(8 * len(batch))
                        for choice, words in zip(struct.unpack(f"<{len(batch)}Q", raw), batch, strict=True):
                            replies.append(integer(choice, minimum=1, maximum=min(words[:2])))
                    self.used += len(replies)
                    return replies
            except BaseException:
                self.failed = True
                if self.process and self.process.returncode is None:
                    try:
                        self.process.kill()
                    except ProcessLookupError:
                        pass
                raise


class Programs:
    def __init__(self, folder, expected, *, policy=None):
        self.root = Path(folder)
        data = (self.root / "programs.json").read_bytes()
        require(digest(data) == reference(expected), "Program release changed")
        self.records = json.loads(data)
        require(
            type(self.records) is dict and len(self.records) <= 256 and identity(self.records) == expected,
            "Invalid program manifest",
        )
        self.policy = policy
        self.id = identity(dict(programs=expected, controller=policy.id if policy else None))
        self.channels = {}
        self.opened = False

    @property
    def checked(self):
        return sum(c.used for c in self.channels.values()) + (self.policy.checked if self.policy else 0)

    @property
    def ready(self):
        return (
            self.opened
            and all(c.ready for c in self.channels.values())
            and (self.policy is None or self.policy.ready)
        )

    async def __aenter__(self):
        require(not self.opened, "Already serving this bundle")
        self.tmp = TemporaryDirectory()
        self.channels = {}
        try:
            for key, receipt in self.records.items():
                name = reference(key)[7:]
                require(receipt["revision"] == REVISION, "Changed Rattle release")
                artifact = self.root / name
                require(
                    not artifact.is_symlink() and artifact.is_file() and artifact.stat().st_size <= 4 << 20,
                    "Invalid program artifact",
                )
                blob = artifact.read_bytes()
                require(digest(blob) == receipt["binary"], "Wrong program binary")
                path = Path(self.tmp.name) / name
                path.write_bytes(blob)
                path.chmod(0o500)
                self.channels[key] = Channel(path)
        except BaseException:
            self.tmp.cleanup()
            raise
        self.opened = True
        return self

    async def __aexit__(self, *_):
        self.opened = False
        try:
            await asyncio.gather(*(c.close() for c in self.channels.values()))
        finally:
            self.tmp.cleanup()

    def authorize(self, algo):
        require(self.ready and algo.id in self.channels, "Checked program unavailable")
        receipt = self.records[algo.id]
        require(receipt["definition"] == source_id(algo), "Program law changed")
        cases = [Witness(tuple(values[:-1]), values[-1]) for values in receipt["witnesses"]]
        source, proof = emit(algo, cases)
        require(
            digest(source.encode()) == receipt["source"] and digest(proof.encode()) == receipt["proof"],
            "Program proof mismatch",
        )

    async def exercise(self):
        for key, row in self.records.items():
            trials = row["witnesses"]
            if trials:
                values = await self.channels[key].decide([case[:-1] for case in trials])
                require(values == [case[-1] for case in trials], "Program does not implement its witnesses")

    async def choose(self, args, count, pressure, position):
        controls = [args[k] for k in sorted(args) if k.startswith("@") and k != "@program"]
        key = "sha256:" + args["@program"][1:]
        (decision,) = await self.channels[key].decide([(count, count, pressure, position, *controls)])
        return decision

    async def apply(self, items, rows):
        remaining = [
            len(item.prompt) - item.offset if row.prompt else item.limit - item.generated
            for item, row in zip(items, rows, strict=True)
        ]
        return await self._run([item.assignment for item in items], rows, remaining)

    async def regions(self, selection, rows, remaining):
        return await self._run([selection] * len(rows), rows, remaining)

    async def _run(self, selections, rows, outstanding):
        groups = defaultdict(list)
        for i, (settings, row, remaining) in enumerate(zip(selections, rows, outstanding, strict=True)):
            args = settings.plan.parameters("prefill" if row.prompt else "decode")
            if "@program" not in args:
                continue
            capacity = settings.chunk if row.prompt else settings.quantum
            controls = [args[k] for k in sorted(args) if k.startswith("@") and k != "@program"]
            key = "sha256:" + args["@program"][1:]
            groups[key].append((i, (remaining, capacity, len(rows), row.ticket.offset + 1, *controls)))
        changed = list(rows)
        for key, group in groups.items():
            values = await self.channels[key].decide([inputs for _, inputs in group])
            for (index, _), value in zip(group, values, strict=True):
                row = rows[index]
                changed[index] = (
                    replace(row, prompt=row.prompt[:value]) if row.prompt else replace(row, grant=value)
                )
        return tuple(changed)


async def enable(args, stack, controller):
    require(
        bool(args.programs) == bool(args.programs_id),
        "Provide both program directory and trusted program ID",
    )
    if args.programs:
        return await stack.enter_async_context(Programs(args.programs, args.programs_id, policy=controller))
    return controller
