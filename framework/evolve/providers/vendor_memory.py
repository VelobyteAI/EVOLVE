from dataclasses import dataclass
from math import prod
from threading import Lock

import torch

from ..library.data import require
from ..vendor.serving_adapter import contract
from ..vendor.serving_adapter.paged import indexable
from .pages import Pages


@dataclass(frozen=True, slots=True, eq=False)
class Memory:
    lease: object
    local: dict
    token: int
    pending: bool

    @property
    def offset(self):
        return self.lease.length + int(not self.pending)


class Arena:
    def __init__(self, model):
        spec = model.spec
        self.device = model.device
        self.append_only = model.append_only
        self.lock = Lock()
        width = spec.paged.page_tokens
        limits = spec.limits
        blocks = limits.pages(width)
        count = limits.slots * (blocks + 1 if self.append_only else 2 * blocks)
        self.pool = Pages(count, width)
        size = count + 1
        self.names = tuple(item.name for item in spec.requests)
        paged = spec.paged
        elements = paged.layers * prod(paged.shape(size)) * paged.dtype.itemsize
        elements += sum(
            prod(item.allocation(size, width)) * item.dtype.itemsize for item in spec.paged_state
        )
        api = getattr(torch, model.device.type, None)
        if hasattr(api, "mem_get_info"):
            require(elements < api.mem_get_info(model.device)[0], "Insufficient memory for vendor state")
        self.kv = [
            torch.zeros(paged.shape(size), device=model.device, dtype=paged.dtype)
            for _ in range(paged.layers)
        ]
        self.state = model.allocate()
        for item in spec.paged_state:
            self.state[item.name] = torch.zeros(
                item.allocation(size, width), device=model.device, dtype=item.dtype
            )
        self.tables = (*self.kv, *(indexable(self.state[item.name]) for item in spec.paged_state))
        self.buffers = contract.input_buffers(limits, width, model.device, spec.inputs, spec.traces)

    def fork(self, prior, additional, issued):
        old = prior.lease if prior else None
        with self.lock:
            if old and not self.append_only:
                lease, fresh, _ = self.pool.reserve(None, old.length + additional)
                copies = zip(fresh[: len(old.ids)], old.ids, strict=True)
            else:
                lease, fresh, tail = self.pool.reserve(old, additional)
                copies = () if tail is None else ((fresh[0], tail),)
            issued.add(lease)
        blocks = torch.tensor([i + 1 for i in fresh], device=self.device)
        for values in self.tables:
            values.index_fill_(0, blocks, 0)
        for dst, src in copies:
            for values in self.tables:
                values[dst + 1].copy_(values[src + 1])
        return lease

    def retain(self, source, length, issued):
        with self.lock:
            lease = self.pool.retain(source, length)
            issued.add(lease)
            return lease

    def drop(self, lease):
        with self.lock:
            self.pool.release(lease)

    def bind(self, index, prior, lease):
        buf = self.buffers
        buf["slot"][index] = index
        buf["continued"][index] = int(prior is not None)
        buf["context"][index] = 0
        buf["block_table"][index].zero_()
        table = torch.tensor([i + 1 for i in lease.ids], device=self.device, dtype=torch.int32)
        buf["block_table"][index, : len(lease.ids)].copy_(table)
        if prior is not None:
            for name in self.names:
                self.state[name][index].copy_(prior.local[name])
        else:
            for name in self.names:
                self.state[name][index].zero_()

    def save(self, index, lease, token, pending):
        local = {name: self.state[name][index].clone() for name in self.names}
        return Memory(lease, local, token, pending)

    def tokens(self, state):
        ids = torch.tensor([i + 1 for i in state.lease.ids], device=self.device)
        history = self.state["history"].index_select(0, ids).reshape(-1)
        return tuple(history[: state.lease.length].cpu().tolist())
