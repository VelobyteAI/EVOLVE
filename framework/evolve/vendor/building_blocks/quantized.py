from typing import Final

import torch
import torch.nn.functional as F

FP8_MAX: Final[float] = 448.0
FP4_MAX: Final[float] = 6.0
FP4_VALUES = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0)
FP4_MIDPOINTS = (0.25, 0.75, 1.25, 1.75, 2.5, 3.5, 5.0)
FP4_UP_ON_TIE = (False, True, False, True, False, True, False)
FP4 = (torch.int8, torch.uint8)


def pow2_ceil(value):
    mantissa, exponent = torch.frexp(value)
    return torch.ldexp(torch.ones_like(value), exponent - (mantissa == 0.5).to(exponent.dtype))


def fp8_quantize(x, block):
    groups = x.unflatten(-1, (-1, block)).float()
    amax = groups.abs().amax(-1, keepdim=True).clamp_min(1e-4)
    scale = pow2_ceil(amax * (1 / FP8_MAX))
    return (groups / scale).clamp(-FP8_MAX, FP8_MAX).to(torch.float8_e4m3fn).flatten(-2), scale.squeeze(-1)


def fp8_dequantize(codes, scale, block, dtype=torch.bfloat16):
    return (codes.float().unflatten(-1, (-1, block)) * scale.float()[..., None]).flatten(-2).to(dtype)


def fp8_fake(x, block):
    return fp8_dequantize(*fp8_quantize(x, block), block, x.dtype)


_FP4_MIDPOINT_CACHE = {}
_FP4_VALUE_CACHE = {}


def _fp4_codes(value):
    cached = _FP4_MIDPOINT_CACHE.get(value.device)
    if cached is None:
        cached = (
            torch.tensor(FP4_MIDPOINTS, dtype=torch.float32, device=value.device),
            torch.tensor(FP4_UP_ON_TIE, device=value.device),
        )
        _FP4_MIDPOINT_CACHE[value.device] = cached
    table, ties = cached
    size = value.abs()[..., None]
    code = ((size > table) | ((size == table) & ties)).sum(-1)
    return (code + 8 * (value < 0)).to(torch.uint8)


def fp4_values(codes):
    table = _FP4_VALUE_CACHE.get(codes.device)
    if table is None:
        table = torch.tensor(FP4_VALUES + tuple(-v for v in FP4_VALUES), dtype=torch.float32, device=codes.device)
        _FP4_VALUE_CACHE[codes.device] = table
    return table[codes.long()]


def fp4_quantize(x, block, scale_dtype):
    groups = x.unflatten(-1, (-1, block)).float()
    amax = groups.abs().amax(-1, keepdim=True)
    if scale_dtype == torch.float8_e4m3fn:
        scale = (amax.clamp_min(FP4_MAX * 2 ** -9) / FP4_MAX).to(torch.float8_e4m3fn).float()
    else:
        scale = pow2_ceil(amax.clamp_min(FP4_MAX * 2 ** -126) * (1 / FP4_MAX))
    codes = _fp4_codes((groups / scale).clamp(-FP4_MAX, FP4_MAX)).flatten(-2)
    return codes[..., 0::2] | (codes[..., 1::2] << 4), scale.squeeze(-1).to(scale_dtype)


def fp4_unpack(packed):
    packed = packed.view(torch.uint8)
    return torch.stack((fp4_values(packed & 0x0F), fp4_values(packed >> 4)), -1).flatten(-2)


def fp4_dequantize(packed, scale, block, dtype=torch.bfloat16):
    values = fp4_unpack(packed).unflatten(-1, (-1, block))
    return (values * scale.float()[..., None]).flatten(-2).to(dtype)


def fp4_fake(x, block, scale_dtype):
    packed, scale = fp4_quantize(x, block, scale_dtype)
    return fp4_dequantize(packed, scale, block, x.dtype)


def weight(value, scale, block):
    if value.dtype in FP4:
        return fp4_dequantize(value, scale, block, torch.float32)
    rows, columns = value.shape
    expanded = scale.float().repeat_interleave(block, 0)[:rows].repeat_interleave(block, 1)[:, :columns]
    return value.float() * expanded


def linear(x, value, scale, block):
    if scale is None:
        return F.linear(x, value)
    return F.linear(fp8_fake(x, block).float(), weight(value, scale, block)).to(torch.bfloat16)
