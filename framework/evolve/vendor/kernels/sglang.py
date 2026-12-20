from importlib.metadata import version

from ...library.data import require

default = False


def revision():
    require(version("sglang") == "1.0.1", "Install the pinned SGLang kernels")
    from sglang.kernels.ops.attention.extend_attention import extend_attention_fwd

    require(callable(extend_attention_fwd), "SGLang attention unavailable")
    return dict(sglang=version("sglang"), triton=version("triton"))


def prepare(worker, frame, history):
    import torch

    width = worker.width_tokens
    lengths = frame.lengths - frame.starts.diff()
    offsets = torch.zeros_like(frame.starts)
    offsets[1:] = torch.cumsum(lengths, 0, dtype=torch.int32)
    size = sum(history)
    if worker.keep_graphs and frame.width == 1 and all(history):
        size = min(len(history) * worker.columns, worker.pool.count) * width
    require(0 <= size < 2**31, "SGLang prefix extent exceeds the index range")
    linear = torch.arange(size, device=worker.device, dtype=torch.int32)
    ids = torch.searchsorted(offsets[1:], linear, right=True)
    ids = ids.clamp_max(len(history) - 1)
    pos = (linear - offsets[ids]).clamp_max(frame.table.shape[1] * width - 1)
    slots = frame.table[ids, pos // width] * width + pos % width
    return offsets, slots


def apply(worker, frame, q, k, v, keys, values, scale):
    import torch
    from sglang.kernels.ops.attention.extend_attention import extend_attention_fwd

    key = keys.flatten(0, 1)
    value = values.flatten(0, 1)
    key.index_copy_(0, frame.slots, k)
    value.index_copy_(0, frame.slots, v)
    starts, slots = frame.private
    out = torch.empty_like(q)
    extend_attention_fwd(
        q,
        k,
        v,
        out,
        key,
        value,
        frame.starts,
        starts,
        slots,
        None,
        True,
        None,
        frame.width,
        1.0,
        1.0,
        sm_scale=scale,
    )
    return out
