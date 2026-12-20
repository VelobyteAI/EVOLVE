import asyncio
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from itertools import count

from ..library.data import integer, require
from .binding import placement, step
from .capacity import limits, slot_limit
from .contract import Outcome, State
from .layout import bind
from .live import Selection
from .ownership import Ownership
from .planning import capabilities, default_plan
from .programs import Programs, authorize
from .routing import decision, prefer
from .tier import Tier
from .transfer import Transfer


@dataclass(frozen=True, slots=True, eq=False)
class Held:
    member: int
    value: object
    offset: int
    epoch: int
    prepared: bool
    request: int | None = None
    plan: str | None = None
    slot: object = field(default_factory=object)


def leaves(provider):
    if isinstance(provider, Tier):
        yield from leaves(provider.inner)
    elif isinstance(provider, Group):
        for item in provider.members:
            yield from leaves(item)
    else:
        yield provider


class Group:
    def __init__(self, catalog, members, plan=None, *, controller=None):
        self.members = tuple(members)
        self.bindings = tuple(placement(p, i) for i, p in enumerate(self.members))
        self.state_capacity = tuple(
            replace(value, overlap=value.overlap + 1) for p in self.members for value in limits(p)
        )
        members = self.members
        context = capabilities(members)
        source = members[0].contract
        require(
            all(m.contract.service_id == source.service_id for m in members), "Different worker operations"
        )
        flat = list(leaves(self))
        require(len({id(x) for x in flat}) == len(flat), "Duplicate worker")
        proposed = plan or default_plan(catalog, context=context)
        checked = bind(catalog, members, proposed)
        require(checked.id == proposed.id, "Stale group configuration")
        self.selection = Selection.from_plan(checked)
        self.programs = controller if isinstance(controller, Programs) else None
        self.controller = self.programs.policy if self.programs else controller
        authorize(self.programs, checked, catalog)
        portable = "portable" in context
        self.contract = replace(
            source,
            capacity=min(65536, sum(m.contract.capacity for m in members)),
            states=(State("member", "opaque", transfer="reconstruct" if portable else "local"),),
            max_transfer_bytes=source.max_transfer_bytes if portable else 0,
            transfer_format=source.transfer_format if portable else None,
            reusable=portable and all(m.contract.reusable for m in members),
        )
        platforms = {m.device.partition(":")[0] for m in members}
        self.device = next(iter(platforms)) if len(platforms) == 1 else "mixed"
        self.error = None
        self.live = set()
        self.owners = [Ownership(m, self.fail) for m in members]
        self.lock = asyncio.Lock()
        self.round = count()
        self.stats = Counter()
        self.request_limit = slot_limit(self, (self.selection,))

    def fail(self, error):
        self.error = error

    @property
    def closed(self):
        return self.error is not None or any(getattr(m, "closed", False) for m in self.members)

    def _load(self):
        return Counter(i for i, _ in {(held.member, held.slot) for held in self.live})

    def _eligible(self, load, exclude=None):
        return [i for i, n in enumerate(self.slots) if i != exclude and load[i] < n]

    def _select(self, load, selection, prompt=(), exclude=None):
        choices = self._eligible(load, exclude)
        require(choices and not self.closed, "Group unavailable")
        return prefer(choices, prompt, selection.policy, lambda i: (load[i], i), self.round)

    async def _prepare(self, row, load, temporary, selection):
        old = row.state
        if old is None:
            require(row.prompt and row.ticket.offset == 0, "No initial worker state")
            index = self._select(load, selection, row.prompt)
            index = await decision(
                self.programs,
                selection,
                "route",
                self._eligible(load),
                index,
                max(1, sum(load.values()) + 1),
                len(row.prompt),
            )
            load[index] += 1
            return Held(index, None, 0, row.ticket.epoch, False)
        require(
            old in self.live
            and old.plan in (None, selection.id)
            and row.ticket.offset == old.offset
            and old.request in (None, row.ticket.request),
            "Unknown or stale group handle",
        )
        if row.prompt or not old.prepared or not selection.codec:
            return old
        index = self._select(load, selection, exclude=old.member)
        eligible = self._eligible(load, old.member)
        index = await decision(
            self.programs, selection, "handoff", eligible, index, max(1, sum(load.values())), old.offset
        )
        load[index] += 1
        ticket = replace(row.ticket, owner=old.member, epoch=old.epoch)
        packet = await Transfer.export(self.members[old.member], old.value, ticket, selection.codec)
        if self.controller:
            bound = Transfer.limit(self.members[old.member].contract, selection.codec)
            await self.controller.check(
                [
                    (
                        (10, old.epoch, old.member, index, len(self.members), len(packet.payload), bound),
                        old.epoch + 1,
                    )
                ]
            )
        raw = await packet.restore(self.members[index], ticket, selection.codec)
        value = self.owners[index].acquire(raw)
        moved = Held(index, value, old.offset, old.epoch + 1, False)
        temporary.add(moved)
        self.stats["transfers"] += 1
        return moved

    async def _execute(self, index, part, temporary, completed, selection):
        worker = self.members[index]
        while part:
            batch = part[: worker.contract.capacity]
            if selection.mode == "direct" and any(row.prompt for _, row, _ in batch):
                batch = batch[:1]
            part = part[len(batch) :]
            calls = []
            for _, row, old in batch:
                ticket = replace(row.ticket, owner=index, epoch=old.epoch, offset=old.offset)
                calls.append(
                    replace(
                        row,
                        ticket=ticket,
                        state=old.value,
                        prompt=row.prompt[: selection.chunk],
                        grant=min(row.grant, selection.quantum),
                    )
                )
            calls = tuple(calls)
            if self.programs:
                calls = await self.programs.regions(
                    selection, calls, [len(r.prompt) or r.grant for _, r, _ in batch]
                )
            if self.controller:
                decisions = [((8, len(calls), worker.contract.capacity), 1)]
                for (_, row, _), call in zip(batch, calls, strict=True):
                    remaining = len(row.prompt) or row.grant
                    grant = len(call.prompt) or call.grant
                    decisions.append(((1, remaining, grant), grant))
                await self.controller.check(decisions)
            results = await self.bindings[index](calls, (selection for _ in calls))
            deltas = self.owners[index].accept(calls, results)
            fresh = []
            for (_, _, previous), call, result, delta in zip(batch, calls, results, deltas, strict=True):
                new = Held(
                    index,
                    result.state,
                    call.ticket.offset + delta,
                    call.ticket.epoch,
                    bool(call.prompt),
                    call.ticket.request,
                    selection.id,
                    previous.slot,
                )
                temporary.add(new)
                fresh.append(new)
            if self.controller:
                results, deltas = await self.controller.authorize(calls, results, deltas, worker.contract)
            self.stats["steps"] += 1
            self.stats["rows"] += len(batch)
            for (key, row, old), new, result, delta in zip(batch, fresh, results, deltas, strict=True):
                if old in temporary:
                    temporary.remove(old)
                    self.owners[index].release(old.value)
                if len(row.prompt) > delta:
                    part.append((key, replace(row, prompt=row.prompt[delta:]), new))
                else:
                    completed[key] = Outcome(row.ticket, new, result.tokens)

    async def step(self, rows):
        return await self.invoke(rows, (self.selection,) * len(rows))

    async def _worker(self, index, groups, temporary, completed):
        for selection, part in groups.values():
            await self._execute(index, part, temporary, completed, selection)

    async def invoke(self, rows, selections):
        async with self.lock:
            require(
                not self.closed and 0 < len(rows) <= self.contract.capacity, "Group unavailable or full"
            )
            borrowed = [row.state for row in rows if row.state is not None]
            require(len(set(borrowed)) == len(borrowed), "Duplicate group borrow")
            load = self._load()
            pending = defaultdict(dict)
            temporary = set()
            completed = [None] * len(rows)
            try:
                for key, (row, selection) in enumerate(zip(rows, selections, strict=True)):
                    old = await self._prepare(row, load, temporary, selection)
                    _, part = pending[old.member].setdefault(selection.id, (selection, []))
                    part.append((key, row, old))
                async with asyncio.TaskGroup() as tasks:
                    for index, part in pending.items():
                        tasks.create_task(self._worker(index, part, temporary, completed))
                for row, outcome in zip(rows, completed, strict=True):
                    outcome.check(self.contract, row)
                require(temporary == {x.state for x in completed}, "Unbalanced group state")
                require(self.error is None, "Worker failed to release state")
                self.live.update(temporary)
                temporary.clear()
                return tuple(completed)
            finally:
                for state in temporary:
                    self.owners[state.member].release(state.value)

    def release(self, state):
        self.live.remove(state)
        self.owners[state.member].release(state.value)
        if self.error:
            raise self.error

    async def export(self, state):
        async with self.lock:
            require(self.contract.wire_id and state in self.live, "Invalid group export")
            return await self.members[state.member].export(state.value)

    async def restore(self, payload, offset):
        async with self.lock:
            integer(offset, minimum=1, maximum=self.contract.context)
            require(0 < len(payload) <= self.contract.max_transfer_bytes, "Invalid group transfer")
            index = self._select(self._load(), self.selection)
            value = await self.members[index].restore(payload, offset)
            state = Held(index, self.owners[index].acquire(value), offset, 0, True)
            self.live.add(state)
            return state

    async def release_barrier(self):
        require(not self.live and not self.error, "Group still owns state")
        for member in self.members:
            if barrier := getattr(member, "release_barrier", None):
                await barrier()

    def installation(self):
        return dict(
            provider="group.v1",
            plan=self.selection.plan.describe(),
            controller=(self.programs or self.controller).id
            if (self.programs or self.controller)
            else None,
            implementations=[
                dict(
                    contract=m.contract.id, device=m.device, component=step(m).id, binding=m.installation()
                )
                for m in self.members
            ],
        )
