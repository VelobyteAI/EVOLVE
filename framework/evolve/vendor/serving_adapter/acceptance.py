import math

import torch

_MIX = (-49064778989728563, -4265267296055464877)
_STREAM = (-7046029254386353131, 1442695040888963407, 6364136223846793005)
_LOW31 = (1 << 31) - 1


def _mix(value):
    for multiplier in _MIX:
        value = (value ^ ((value >> 33) & _LOW31)) * multiplier
    return value ^ ((value >> 33) & _LOW31)


def uniform(seed, positions, salt, vocabulary=None):
    key = seed[:, None] * _STREAM[0] + positions.long() * _STREAM[1] + salt * _STREAM[2]
    if vocabulary is not None:
        key = key[..., None] + torch.arange(vocabulary, device=key.device)

    width = 1 - int(math.log2(torch.finfo(torch.float32).eps))
    bits = (_mix(key) >> (64 - width)) & ((1 << width) - 1)
    return (bits.float() + 0.5) / float(1 << width)


def probabilities(logits, temperature, top_k, top_p):
    scale = torch.where(temperature > 0, temperature, 1.0)
    tempered = logits.float() / scale[:, None, None]
    ordered, order = tempered.sort(-1, descending=True)
    rank = torch.arange(logits.shape[-1], device=logits.device)
    keep_k = (top_k[:, None, None] <= 0) | (rank < top_k[:, None, None])
    ordered = torch.where(keep_k, ordered, float("-inf"))
    probs = ordered.softmax(-1)
    keep_p = ((probs.cumsum(-1) - probs) < top_p[:, None, None]) | (top_p[:, None, None] >= 1)
    ordered = torch.where(keep_p, ordered, float("-inf"))
    filtered = torch.full_like(tempered, float("-inf")).scatter(-1, order, ordered)
    return filtered.softmax(-1)


def _draw(distribution, seed, positions):
    race = -torch.log(uniform(seed, positions, 1, distribution.shape[-1]))
    return (distribution / race).argmax(-1)


def accept(logits, drafts, draft_len, positions, temperature, top_k, top_p, seed):
    rows, width = logits.shape[:2]
    index = torch.arange(width - 1, device=logits.device)
    greedy = logits.argmax(-1)
    probs = probabilities(logits, temperature, top_k, top_p)
    drafted = drafts[:, :width - 1].long()
    padded = torch.cat([drafted, drafted.new_zeros(rows, 1)], 1)
    in_draft = index[None, :] < draft_len[:, None]
    draft_prob = probs[:, :-1].gather(-1, drafted[..., None])[..., 0]
    sampled_ok = uniform(seed, positions[:, :-1], 0) < draft_prob
    greedy_ok = drafted == greedy[:, :-1]
    ok = torch.where((temperature > 0)[:, None], sampled_ok, greedy_ok) & in_draft
    accepted = ok.int().cumprod(-1).sum(-1)
    position = torch.arange(width, device=logits.device)[None, :]
    rejected = torch.zeros_like(probs).scatter(-1, padded[..., None], 1.0)
    rejected = rejected * (position < draft_len[:, None])[..., None]
    residual = probs * (1 - rejected)
    residual = residual / residual.sum(-1, keepdim=True).clamp_min(torch.finfo(torch.float32).tiny)
    token = torch.where((temperature > 0)[:, None], _draw(residual, seed, positions), greedy)
    final = token.gather(1, accepted[:, None].long())
    committed = torch.where(position < accepted[:, None], padded, final)
    return committed.int(), (accepted + 1).int()
