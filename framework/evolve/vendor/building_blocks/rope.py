import math

import torch


def frequencies(dim, original, base, factor, beta_fast, beta_slow):
    freqs = 1.0 / (base ** (torch.arange(0, dim, 2, dtype=torch.float32) / dim))
    if original > 0:
        def corrected(rotations):
            return dim * math.log(original / (rotations * 2 * math.pi)) / (2 * math.log(base))
        low = max(math.floor(corrected(beta_fast)), 0)
        high = min(math.ceil(corrected(beta_slow)), dim - 1)
        ramp = ((torch.arange(dim // 2, dtype=torch.float32) - low) / max(high - low, 1e-3)).clamp(0, 1)
        smooth = 1 - ramp
        freqs = freqs / factor * (1 - smooth) + freqs * smooth
    return freqs


def rotate(x, positions, freqs, inverse=False):
    angles = positions.float()[..., None] * freqs.to(x.device)
    turn = torch.polar(torch.ones_like(angles), angles)
    if inverse:
        turn = turn.conj()
    while turn.dim() < x.dim():
        turn = turn.unsqueeze(-2)
    pairs = torch.view_as_complex(x.float().unflatten(-1, (-1, 2)).contiguous())
    return torch.view_as_real(pairs * turn).flatten(-2).to(x.dtype)


def rope_tail(x, positions, freqs, width, inverse=False):
    return torch.cat((x[..., :-width], rotate(x[..., -width:], positions, freqs, inverse)), -1)
