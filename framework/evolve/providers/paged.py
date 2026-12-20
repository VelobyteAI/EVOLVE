import sys
from collections import OrderedDict
from contextvars import ContextVar
from dataclasses import replace
from threading import Lock

from ..library.data import identity, integer, require
from ..observation import probes
from ..runtime.capacity import Capacity
from ..runtime.contract import State
from . import page_ops
from .batched import BatchedStep
from .causal import CausalStep
from .graphed import CAPTURE
from .pages import Pages

ALLOCATED = ContextVar("allocated")


class PagedStep(BatchedStep):
    def __init__(self, *args, page_count, page_tokens, graph_entries=0, page_backend=None, **kwargs):
        require(not kwargs.get("capture"), "Capture the source before attaching paged attention")
        super().__init__(*args, **kwargs)
        from ..vendor.kernels import BACKENDS, choices

        self.kernel_id = choices()[0] if page_backend is None else page_backend
        require(self.kernel_id in BACKENDS, "Unknown paged kernel")
        self.kernel = BACKENDS[self.kernel_id]
        self.layers, self.backend = page_ops.install(self)
        require(page_tokens in (16, 32, 64), "Unsupported page width")
        self.width_tokens = page_tokens
        self.pool = Pages(page_count, page_tokens)
        self.state_capacity = (Capacity(page_count, page_tokens, 2 if self.width > 1 else 1),)
        self.page_lock = Lock()
        self.columns = (self.contract.context + page_tokens - 1) // page_tokens
        require(page_count > self.columns, "Insufficient capacity for a full request and its successor")
        self.keep_graphs = integer(graph_entries, minimum=0, maximum=256)
        self.graphs = OrderedDict()
        self.captures = self.replays = self.replay_rows = 0
        self.paged_rows = self.attention_layers = self.cache_writes = 0
        self.contract = replace(
            self.contract,
            observations="greedy.paged.v1",
            states=(
                *(
                    replace(s, representation="paged.nhd.v1") if s.name == "kv" else s
                    for s in self.contract.states
                ),
                State("pages", "leases", lifetime="model", transfer="local"),
            ),
            transfer_format=identity(
                [
                    "paged.v1",
                    self.kernel_id,
                    self.backend,
                    page_tokens,
                    self.shape,
                    str(self.dtype),
                    sys.byteorder,
                ]
            ),
        )
        self.allocate()

    def allocate(self):
        import torch

        layers, heads, width = self.shape
        shape = (layers, self.pool.count, self.width_tokens, heads, width)
        with torch.cuda.device(self.device):
            need = layers * self.pool.count * self.width_tokens * heads * width * 2
            require(need < torch.cuda.mem_get_info()[0], "Insufficient physical memory for selected pages")
            self.arena = torch.empty(shape, device=self.device, dtype=self.dtype)
            self.scale = torch.ones(1, device=self.device)

    def offload(self):
        require(not self.pool.live, "Page owners are still active")
        self.graphs.clear()
        self.arena = None
        self.scale = None

    def validate_weights(self):
        import torch

        self.allocate()
        issued = set()
        active = ALLOCATED.set(issued)
        try:
            with torch.inference_mode():
                result = list(self._batch([None], [(0,)]))
                require(len(result) == 1, "No warm-up results")
        finally:
            ALLOCATED.reset(active)
            for lease in issued:
                self._drop(lease)

    @property
    def page_high_water(self):
        return self.pool.high_water

    @property
    def pages_held(self):
        return len(self.pool.refs)

    def _reserve(self, state, n):
        prior = state.tensors if state is not None else None
        with self.page_lock:
            lease, new, tail = self.pool.reserve(prior, n)
        ALLOCATED.get().add(lease)
        return lease, new, tail

    def _drop(self, lease):
        with self.page_lock:
            self.pool.release(lease)

    def _frame(self, states, inputs, leases):
        import torch

        ids, positions, gather, lengths, slots, table = [], [], [], [], [], []
        starts = [0]
        fresh, copies = [], []
        for state, tokens in zip(states, inputs, strict=True):
            lease, new, tail = self._reserve(state, len(tokens))
            fresh.extend(new)
            if tail is not None:
                copies.append((new[0], tail))
            leases.append(lease)
            ids.extend(tokens)
            begin = lease.length - len(tokens)
            positions.extend(range(begin, lease.length))
            slots.extend(self.pool.slot(lease, index) for index in range(begin, lease.length))
            starts.append(len(ids))
            gather.append(len(ids) - 1)
            lengths.append(lease.length)
            table.append(list(lease.ids) + [0] * (self.columns - len(lease.ids)))

        def tensor(values, dtype=torch.long):
            return torch.tensor(values, device=self.device, dtype=dtype)

        self.arena.index_fill_(1, tensor(fresh), 0)
        for target, source in copies:
            self.arena[:, target].copy_(self.arena[:, source])
        frame = page_ops.Frame(
            tensor([ids]),
            tensor([positions]),
            tensor(gather),
            tensor(lengths, torch.int32),
            tensor(starts, torch.int32),
            tensor(slots),
            tensor(table, torch.int32),
            max(map(len, inputs)),
        )

        history = [lease.length - len(tokens) for lease, tokens in zip(leases, inputs, strict=True)]
        frame.private = self.kernel.prepare(self, frame, history)
        return frame

    def _batch(self, states, inputs):
        import torch

        leases = []
        with torch.cuda.device(self.device):
            begin = probes.now()
            frame = self._frame(states, inputs, leases)
            probes.mark(10, begin, value=frame.ids.numel())
            begin = probes.now()
            count = len(states)
            if self.keep_graphs and frame.width == 1 and all(states):
                if count not in self.graphs:
                    if len(self.graphs) == self.keep_graphs:
                        self.graphs.popitem(last=False)
                    with CAPTURE:
                        self.graphs[count] = page_ops.Replay(self, frame)
                    self.captures += 1
                self.graphs.move_to_end(count)
                tokens = self.graphs[count].run(frame)
                self.replays += 1
                self.replay_rows += count
            else:
                tokens = page_ops.execute(self, frame)
            probes.mark(9, begin)
            begin = probes.now()
            values = tokens.cpu().tolist()
            probes.mark(11, begin, value=len(values))
        active = ALLOCATED.get()
        for state in states:
            if state is not None and state.tensors in active:
                active.remove(state.tensors)
                self._drop(state.tensors)
        self.launches += 1
        self.forward_rows += count
        self.paged_rows += count
        self.input_tokens += len(frame.slots)
        self.attention_layers += len(self.layers)
        self.cache_writes += len(self.layers) * len(frame.slots)
        yield from zip(values, leases, strict=True)

    def _retain(self, lease, length):
        require(lease in self.pool.live and lease.length == length, "Wrong cache generation")
        return lease

    async def step(self, rows):
        issued = set()
        token = ALLOCATED.set(issued)
        try:
            results = await super().step(rows)
            issued.difference_update(r.state.tensors for r in results)
            return results
        finally:
            ALLOCATED.reset(token)
            for lease in issued:
                self._drop(lease)

    def release(self, state):
        super().release(state)
        self._drop(state.tensors)

    async def release_barrier(self):
        require(
            not self.pool.live and not self.pool.refs and len(self.pool.available) == self.pool.count,
            "Unreleased cache pages",
        )

    def _export(self, state):
        import torch

        header = CausalStep._export(self, state)
        lease = self._retain(state.tensors, len(state.tokens))
        with torch.inference_mode():
            indices = torch.tensor(lease.ids, device=self.device)
            joined = self.arena.index_select(1, indices).flatten(1, 2)
            return header + joined[:, : lease.length].contiguous().view(torch.uint8).cpu().numpy().tobytes()

    def _recover(self, payload, history, prompt_length, token):
        import torch

        layers, heads, width = self.shape
        n = len(history)
        require(len(payload) == n * layers * self.stride, "Invalid paged extent")
        lease, _, _ = self._reserve(None, n)
        values = torch.frombuffer(bytearray(payload), dtype=self.dtype).view(layers, n, heads, width)
        padded = torch.nn.functional.pad(values, (0, 0, 0, 0, 0, len(lease.ids) * self.width_tokens - n))
        blocks = padded.view(layers, len(lease.ids), self.width_tokens, heads, width)
        indices = torch.tensor(lease.ids, device=self.device)
        self.arena.index_copy_(1, indices, blocks.to(self.device))
        return lease

    async def restore(self, payload, offset):
        issued = set()
        token = ALLOCATED.set(issued)
        try:
            state = await super().restore(payload, offset)
            issued.remove(state.tensors)
            return state
        finally:
            ALLOCATED.reset(token)
            for lease in issued:
                self._drop(lease)

    def installation(self):
        return {
            **super().installation(),
            "provider": "paged-attention.v1",
            "page_count": self.pool.count,
            "page_tokens": self.width_tokens,
            "backend": self.backend,
            "kernel": self.kernel_id,
            "graph_entries": self.keep_graphs,
        }
