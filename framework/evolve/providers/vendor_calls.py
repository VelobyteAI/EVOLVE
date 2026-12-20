import torch

from ..library.data import require
from ..observation import probes
from ..runtime.contract import Outcome
from ..vendor.serving_adapter import contract
from .vendor_memory import Memory


class Calls:
    def __init__(self, model, arena):
        self.model = model
        self.arena = arena
        self.buffers = arena.buffers
        self.device = model.device
        self.width = model.spec.limits.draft
        self.launches = 0
        self.validated = 0
        self.accepted = 0

    def issue(self, case):
        begin = probes.now()
        self.model.entry(case)(self.arena.kv, self.arena.state, self.buffers)
        self.launches += 1
        probes.mark(9, begin)

    def prompt(self, prior, tokens, issued):
        start = probes.now()
        lease = self.arena.fork(prior, len(tokens), issued)
        self.arena.bind(0, prior, lease)
        buf = self.buffers
        buf["kind"][0] = contract.KIND_PREFILL
        buf["new_tokens"][0] = len(tokens)
        buf["tokens"][: len(tokens)].copy_(torch.tensor(tokens, device=self.device, dtype=torch.int32))
        buf["final"][0] = 1
        probes.mark(10, start, value=len(tokens))
        context = len(lease.ids) * self.model.page_tokens
        self.issue(contract.Case("prefill", rows=1, context=context, tokens=len(tokens)))
        start = probes.now()
        token = int(buf["committed"][0, 0].item())
        probes.mark(11, start, value=1)
        return self.arena.save(0, lease, token, True)

    def generate(self, batch, issued):
        start = probes.now()
        leases = []
        for i, row in enumerate(batch):
            grant = min(self.width + 1, row.grant)
            lease = self.arena.fork(row.state, grant, issued)
            self.arena.bind(i, row.state, lease)
            leases.append(lease)
            self.buffers["kind"][i] = contract.KIND_DECODE
            self.buffers["draft_len"][i] = grant - 1
        probes.mark(10, start, value=len(batch))
        context = max(len(lease.ids) for lease in leases) * self.model.page_tokens
        self.issue(contract.Case("step", rows=len(batch), context=context))
        start = probes.now()
        host = (
            torch.cat(
                (
                    self.buffers["num_committed"][: len(batch), None],
                    self.buffers["committed"][: len(batch)],
                ),
                1,
            )
            .cpu()
            .tolist()
        )
        probes.mark(11, start, value=len(batch))
        for i, (row, lease, record) in enumerate(zip(batch, leases, host, strict=True)):
            count = record[0]
            self.validated += 1
            require(1 <= count <= min(self.width + 1, row.grant), "Invalid vendor advance")
            length = next((j for j in range(1, count + 1) if record[j] in row.stop), count)
            values = tuple(record[1 : length + 1])
            self.accepted += length - 1
            extent = row.state.lease.length + length
            if length != count:
                self.arena.state["context"][i] = extent
                self.arena.state["last"][i] = values[-1]
                self.arena.state["draft_len"][i] = 0
            if extent != lease.length:
                lease = self.arena.retain(lease, extent, issued)
            yield Outcome(row.ticket, self.arena.save(i, lease, values[-1], False), values)

    def advance(self, rows, issued):
        result = [None] * len(rows)
        batch = []
        for i, row in enumerate(rows):
            old = row.state
            if row.prompt:
                result[i] = Outcome(row.ticket, self.prompt(old, row.prompt, issued))
            elif old.pending:
                lease = self.arena.retain(old.lease, old.lease.length, issued)
                result[i] = Outcome(row.ticket, Memory(lease, old.local, old.token, False), (old.token,))
            else:
                batch.append(i)
        if batch:
            outputs = self.generate([rows[i] for i in batch], issued)
            for i, value in zip(batch, outputs, strict=True):
                result[i] = value
        return tuple(result)
