from collections import OrderedDict
from dataclasses import replace
from threading import Lock

from ..library.data import integer, require
from .packed import PackedStep

CAPTURE = Lock()


class Replay:
    def __init__(self, target, count, extent):
        import torch

        self.extent = extent
        self.count = count
        d = target.device
        layers, heads, width = target.shape
        self.fixed = torch.zeros((layers, count, heads, extent, width), device=d, dtype=target.dtype)
        self.ids = torch.zeros((count, 1), device=d, dtype=torch.long)
        self.positions = torch.ones_like(self.ids)
        self.valid = torch.ones((count, extent + 1), device=d, dtype=torch.long)
        self.graph = torch.cuda.CUDAGraph()
        stream = torch.cuda.Stream(device=d)
        stream.wait_stream(torch.cuda.current_stream(d))
        with torch.cuda.stream(stream):
            self.compute(target)
            self.compute(target)
        stream.synchronize()
        with torch.cuda.graph(self.graph, stream=stream, capture_error_mode="thread_local"):
            self.tokens, self.tail = self.compute(target)

    def compute(self, target):
        import torch

        options = dict(logits_to_keep=1) if target.last_only else {}
        output = target.module.inner(
            input_ids=self.ids,
            position_ids=self.positions,
            attention_mask=self.valid,
            past_key_values=target._cache(self.fixed.unbind()),
            use_cache=True,
            **options,
        )
        values = target._tensors(output.past_key_values)
        require(
            values
            and len(values) == target.shape[0]
            and all(
                v.shape == (self.count, target.shape[1], self.extent + 1, target.shape[2]) for v in values
            ),
            "Model cannot preserve static KV layout",
        )
        return output.logits[:, -1].argmax(-1), torch.stack([v[:, :, -1:] for v in values])

    def run(self, target, states, inputs):
        import torch

        lengths = [len(s.tokens) for s in states]
        self.fixed.zero_()
        for i, state in enumerate(states):
            self.fixed[:, i, :, -lengths[i] :, :].copy_(state.tensors)
        self.ids.copy_(torch.as_tensor(inputs, device=target.device))
        self.positions.copy_(torch.as_tensor(lengths, device=target.device)[:, None])
        mask = [[0] * (self.extent - n) + [1] * (n + 1) for n in lengths]
        self.valid.copy_(torch.as_tensor(mask, device=target.device))
        self.graph.replay()
        ids = self.tokens.cpu().tolist()
        for i, (token, state) in enumerate(zip(ids, states, strict=True)):
            yield token, torch.cat((state.tensors, self.tail[:, i]), dim=2)


class GraphedStep(PackedStep):
    def __init__(self, *args, graph_tokens, graph_entries, **kwargs):
        super().__init__(*args, **kwargs)
        require(self.device.startswith("cuda"), "CUDA graph mode requires CUDA")
        self.extent = integer(graph_tokens, minimum=1, maximum=self.contract.context - 1)
        self.keep_graphs = integer(graph_entries, minimum=1, maximum=256)
        self.contract = replace(self.contract, observations=f"greedy.graph.v1.t{self.extent}")
        self.graphs = OrderedDict()
        self.captures = 0
        self.replays = 0
        self.replay_rows = 0

    def _batch(self, states, inputs):
        import torch

        if any(s is None or len(s.tokens) > self.extent for s in states) or any(
            len(t) != 1 for t in inputs
        ):
            yield from super()._batch(states, inputs)
            return
        count = len(states)
        with torch.cuda.device(self.device):
            if count not in self.graphs:
                if len(self.graphs) == self.keep_graphs:
                    self.graphs.popitem(last=False)
                with CAPTURE:
                    self.graphs[count] = Replay(self, count, self.extent)
                self.captures += 1
            self.graphs.move_to_end(count)
            yield from self.graphs[count].run(self, states, inputs)
        self.launches += 1
        self.forward_rows += count
        self.input_tokens += count
        self.replays += 1
        self.replay_rows += count

    def installation(self):
        return {
            **super().installation(),
            "provider": "captured-batch.v1",
            "graph_tokens": self.extent,
            "graph_entries": self.keep_graphs,
        }
