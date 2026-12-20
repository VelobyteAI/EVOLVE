import struct
import sys

import torch

from ..library.data import identity, require
from .vendor_memory import Memory


class Wire:
    def __init__(self, arena, program, auxiliary):
        self.arena = arena
        self.layers = len(arena.kv)
        self.format = identity(["vendor.pages.v1", program.spec.layout(), auxiliary, sys.byteorder])
        self.prefix = 1 + sum(self.size(arena.state[name][0]) for name in arena.names)
        self.stride = sum(self.size(table[0]) for table in arena.tables) // arena.pool.width
        self.maximum = self.prefix + program.spec.limits.model_len * self.stride

    @staticmethod
    def size(tensor):
        return tensor.numel() * tensor.element_size()

    def encode(self, item):
        def data(value):
            return value.contiguous().reshape(-1).view(torch.uint8).cpu().numpy().tobytes()

        out = [struct.pack("<?", item.pending)]
        out.extend(data(item.local[name]) for name in self.arena.names)
        ids = torch.tensor([i + 1 for i in item.lease.ids], device=self.arena.device)
        for i, component in enumerate(self.arena.tables):
            part = component.index_select(0, ids)
            if i < self.layers:
                part = part.transpose(1, 2)
            out.append(data(part.flatten(0, 1)[: item.lease.length]))
        return b"".join(out)

    def decode(self, payload, offset, issued):
        require(type(payload) is bytes and payload and payload[0] <= 1, "Invalid vendor state")
        pending = bool(payload[0])
        extent = offset - int(not pending)
        require(extent > 0 and len(payload) == self.prefix + extent * self.stride, "Invalid state extent")
        cursor = 1

        def read(value):
            nonlocal cursor
            end = cursor + self.size(value)
            raw = torch.frombuffer(bytearray(payload[cursor:end]), dtype=torch.uint8)
            value.copy_(raw.view(value.dtype).reshape(value.shape))
            cursor = end

        local = {}
        for name in self.arena.names:
            value = torch.empty_like(self.arena.state[name][0])
            read(value)
            local[name] = value
        require(local["context"].item() == extent, "Context state mismatch")
        lease = self.arena.fork(None, extent, issued)
        ids = torch.tensor([i + 1 for i in lease.ids], device=self.arena.device)
        for i, component in enumerate(self.arena.tables):
            part = torch.zeros(
                (len(lease.ids), *component.shape[1:]), device=component.device, dtype=component.dtype
            )
            if i < self.layers:
                part = part.transpose(1, 2).contiguous()
            read(part.flatten(0, 1)[:extent])
            component.index_copy_(0, ids, part.transpose(1, 2) if i < self.layers else part)
        require(cursor == len(payload), "Invalid transfer payload")
        return Memory(lease, local, local["last"].item(), pending)
