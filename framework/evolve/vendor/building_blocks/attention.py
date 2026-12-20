import math

import torch


def causal(positions, keys, dtype, window=None):
    key = torch.arange(keys, device=positions.device)[None, None, :]
    seen = key <= positions[:, :, None]
    if window is not None:
        seen = seen & (key > positions[:, :, None] - window)
    hidden = torch.full((), torch.finfo(dtype).min, dtype=dtype, device=positions.device)
    return torch.where(seen, torch.zeros((), dtype=dtype, device=positions.device), hidden)[:, None]


def grouped_query_attention(query, keys, values, attention_mask, scaling):
    groups = query.shape[1] // keys.shape[2]
    keys = keys.transpose(1, 2).repeat_interleave(groups, 1).to(query.dtype)
    values = values.transpose(1, 2).repeat_interleave(groups, 1).to(query.dtype)
    weights = torch.matmul(query, keys.transpose(2, 3)) * scaling
    if attention_mask is not None:
        weights = weights + attention_mask
    weights = torch.softmax(weights, -1, dtype=torch.float32).to(query.dtype)
    return torch.matmul(weights, values).transpose(1, 2).contiguous()


def attention_with_sink(query, keys, valid, sink, scale):
    keys = keys.masked_fill(~valid[..., None], 0)
    scores = torch.einsum("nhd,nkd->nhk", query.float(), keys.float()) * scale
    scores = scores.masked_fill(~valid[:, None, :], -math.inf)
    peak = scores.amax(-1, keepdim=True).clamp_min(-1e30)
    weights = torch.exp(scores - peak)
    total = weights.sum(-1, keepdim=True) + torch.exp(sink.float()[None, :, None] - peak)
    out = torch.einsum("nhk,nkd->nhd", weights.to(torch.bfloat16).float(), keys.float())
    return (out / total).to(torch.bfloat16)
