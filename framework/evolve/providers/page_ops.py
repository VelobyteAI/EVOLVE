from contextvars import ContextVar
from dataclasses import dataclass
from importlib.metadata import version

from ..library.data import require
from .graphed import CAPTURE

FRAME = ContextVar("attention")
KERNEL = "evolve_paged_v1"


@dataclass(slots=True)
class Frame:
    ids: object
    positions: object
    gather: object
    lengths: object
    starts: object
    slots: object
    table: object
    width: int
    private: tuple = ()

    def load(self, other):
        for a, b in zip(self.private, other.private, strict=True):
            a.copy_(b)
        for name in ("ids", "positions", "lengths", "slots", "table"):
            getattr(self, name).copy_(getattr(other, name))


def attend(layer, q, k, v, mask, **opts):
    worker, frame, seen = FRAME.get()
    require(
        layer is worker.layers[len(seen)]
        and mask is None
        and opts.get("sliding_window") is None
        and not opts.get("dropout"),
        "Unsupported attention contract",
    )
    require(
        q.shape[0] == 1
        and k.shape == v.shape
        and k.shape[1:] == (worker.shape[1], frame.slots.numel(), worker.shape[2]),
        "Unexpected key or value layout",
    )
    seq = q.shape[2]
    require(
        q.shape[3] == worker.shape[2]
        and seq == frame.slots.numel()
        and q.shape[1] % k.shape[1] == 0
        and q.dtype == k.dtype == v.dtype == worker.dtype,
        "Unexpected query layout",
    )
    idx = 2 * len(seen)
    seen.append(layer)
    q, k, v = [t[0].transpose(0, 1).contiguous() for t in (q, k, v)]
    keys, values = worker.arena[idx : idx + 2]
    out = worker.kernel.apply(worker, frame, q, k, v, keys, values, opts["scaling"])
    return out.unsqueeze(0), None


def install(target):
    import torch
    from transformers import AttentionInterface

    worker_revision = target.kernel.revision()
    net = target.module.inner
    require(
        target.device.startswith("cuda") and target.dtype in (torch.bfloat16, torch.float16),
        "Use CUDA with 16-bit floating point weights",
    )
    require(target.shape[2] in (64, 128, 256) and target.last_only, "Unsupported head or logits contract")
    require(
        version("transformers") == "5.22.2",
        "Use the qualified paged kernel versions",
    )
    require(
        net.config.model_type in ("qwen3", "llama")
        and not getattr(net.config, "is_encoder_decoder", False),
        "Expected a qualified causal transformer",
    )
    layers = tuple(layer.self_attn for layer in net.model.layers)
    require(
        len(layers) * 2 == target.shape[0]
        and all(getattr(layer, "sliding_window", None) is None for layer in layers),
        "Full attention layers required",
    )
    with CAPTURE:
        table = AttentionInterface()
        require(KERNEL not in table or table[KERNEL] is attend, "Attention adapter name in use")
        AttentionInterface.register(KERNEL, attend)
        net.set_attn_implementation(KERNEL)
        require(net.config._attn_implementation == KERNEL, "Attention adapter unavailable")
    toolchain = worker_revision
    return layers, toolchain


def execute(owner, frame):
    seen = []
    token = FRAME.set((owner, frame, seen))
    try:
        output = owner.module.inner(
            input_ids=frame.ids, position_ids=frame.positions, use_cache=False, logits_to_keep=frame.gather
        )
        require(len(seen) == len(owner.layers), "Skipped attention call")
        require(
            output.logits.shape == (1, frame.lengths.numel(), owner.contract.vocabulary),
            "Unexpected output extent",
        )
        return output.logits[0].argmax(-1)
    finally:
        FRAME.reset(token)


class Replay:
    def __init__(self, owner, frame):
        import torch

        self.frame = frame
        stream = torch.cuda.Stream(device=owner.device)
        stream.wait_stream(torch.cuda.current_stream(owner.device))
        with torch.cuda.stream(stream):
            execute(owner, frame)
            execute(owner, frame)
        stream.synchronize()
        self.graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(self.graph, stream=stream, capture_error_mode="thread_local"):
            self.values = execute(owner, frame)

    def run(self, frame):
        if self.frame is not frame:
            self.frame.load(frame)
        self.graph.replay()
        return self.values
