import asyncio

import torch

from ..library.data import identity, integer, require
from ..runtime.capacity import Capacity
from ..runtime.completion import complete
from ..runtime.contract import Contract, State
from . import device as devices
from . import intake
from .vendor_calls import Calls
from .vendor_memory import Arena, Memory
from .vendor_wire import Wire


class VendorStep:
    def __init__(self, name, key, source, program):
        spec = program.spec
        self.program = program
        self.device = str(program.device)
        self.key = key
        self.module = program.model
        self.arena = Arena(program)
        self.calls = Calls(program, self.arena)
        self.wire = Wire(self.arena, program, self.auxiliary())
        self.live = set()
        self.lock = asyncio.Lock()
        maximum = self.wire.maximum if self.wire.maximum <= 2**30 else 0
        transfer = "copy" if maximum else "local"
        self.contract = Contract(
            name,
            identity([source, program.source]),
            program.config.vocab_size,
            spec.limits.model_len,
            spec.limits.rows,
            (
                State("input", "u32", transfer=transfer),
                State("vendor", "paged", transfer=transfer),
                State("model", "tensors", lifetime="model", transfer="local"),
                State("workspace", "tensors", lifetime="invocation", transfer="local"),
            ),
            max_transfer_bytes=maximum,
            transfer_format=self.wire.format if maximum else None,
            reusable=bool(maximum),
            observations="greedy.vendor.v1",
        )
        pool = self.arena.pool
        self.state_capacity = (
            Capacity(pool.count, pool.width, 1)
            if program.append_only
            else Capacity(pool.count // 2, pool.width, 0),
        )
        devices.finish(self.device)

    @property
    def launches(self):
        return self.calls.launches

    @property
    def accepted(self):
        return self.calls.accepted

    def auxiliary(self):
        auxiliary = self.program.drafter
        return identity(
            [getattr(auxiliary, "config", None), intake.tensor_id(getattr(auxiliary, "weights", {}))]
        )

    def installation(self):
        from importlib.metadata import version

        import safetensors

        return dict(
            provider="vendor.v1",
            source=self.key,
            toolchain=devices.binding(self.device, self.module),
            transformers=version("transformers"),
            safetensors=safetensors.__version__,
            weight=intake.weight_id(self.module),
            settings=self.program.parameters,
            layout=self.state_layout(),
            auxiliary=self.auxiliary(),
        )

    def state_layout(self):
        return self.program.spec.layout()

    def _execute(self, work, *args):
        try:
            with torch.inference_mode():
                return work(*args)
        finally:
            devices.finish(self.device)

    def _check(self, row):
        if row.state is None:
            require(row.prompt and row.ticket.offset == 0, "Expected input at the first step")
        else:
            require(
                row.state in self.live and row.ticket.offset == row.state.offset, "Invalid vendor state"
            )
            require(not row.prompt or row.state.pending, "Cannot append after generation")
        self.contract.tokens(row.prompt)
        require(
            not row.prompt or row.ticket.offset + len(row.prompt) < self.contract.context,
            "No room for generation",
        )
        require(
            row.ticket.offset + (len(row.prompt) or row.grant) <= self.contract.context, "Context overflow"
        )

    async def step(self, rows):
        require(0 < len(rows) <= self.contract.capacity, "Invalid batch extent")
        async with self.lock:
            for row in rows:
                self._check(row)
            issued = set()
            try:
                result = await complete(self._execute, self.calls.advance, rows, issued)
                for out in result:
                    self.contract.tokens((out.state.token, *out.tokens))
                issued.difference_update(out.state.lease for out in result)
                self.live.update(out.state for out in result)
                return result
            finally:
                for lease in issued:
                    self.arena.drop(lease)

    def release(self, state):
        self.live.remove(state)
        self.arena.drop(state.lease)

    async def clone(self, state):
        async with self.lock:
            require(state in self.live, "Invalid vendor state")
            issued = set()
            lease = self.arena.retain(state.lease, state.lease.length, issued)
            local = {name: value.clone() for name, value in state.local.items()}
            copy = Memory(lease, local, state.token, state.pending)
            self.live.add(copy)
            return copy

    async def release_barrier(self):
        require(not self.live and not self.arena.pool.live, "Live vendor state remains")

    async def export(self, state):
        async with self.lock:
            require(self.contract.wire_id and state in self.live, "State cannot move")
            return await complete(self._execute, self.wire.encode, state)

    def _restore(self, payload, offset, issued):
        item = self.wire.decode(payload, offset, issued)
        self.contract.tokens((item.token, *self.arena.tokens(item)))
        self.contract.tokens(tuple(item.local["drafts"].cpu().tolist()))
        integer(item.local["draft_len"].item(), minimum=0, maximum=self.program.spec.limits.draft)
        return item

    async def restore(self, payload, offset):
        async with self.lock:
            require(self.contract.wire_id and 0 < offset <= self.contract.context, "State cannot move")
            issued = set()
            try:
                item = await complete(self._execute, self._restore, payload, offset, issued)
                issued.remove(item.lease)
                self.live.add(item)
                return item
            finally:
                for lease in issued:
                    self.arena.drop(lease)
