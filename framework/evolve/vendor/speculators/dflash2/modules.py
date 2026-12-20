import torch
from torch.nn import functional as F


def rms_norm(x, weight, eps):
    variance = x.float().pow(2).mean(-1, keepdim=True)
    return weight * (x.float() * torch.rsqrt(variance + eps)).to(x.dtype)


class Rope:

    def __init__(self, head_dim, theta, device):
        self.inv_freq = 1.0 / theta ** (torch.arange(0, head_dim, 2, dtype=torch.float32, device=device) / head_dim)

    def __call__(self, x, positions):
        freqs = positions[..., None].float() * self.inv_freq
        angles = torch.cat((freqs, freqs), -1)[..., None, :]
        cos, sin = angles.cos().to(x.dtype), angles.sin().to(x.dtype)
        half = x.shape[-1] // 2
        rotated = torch.cat((-x[..., half:], x[..., :half]), -1)
        return x * cos + rotated * sin


def heads(x, head_dim):
    return x.unflatten(-1, (x.shape[-1] // head_dim, head_dim))


def context_kv(w, prefix, x, positions, rope, head_dim, eps):
    key = rms_norm(heads(F.linear(x, w[prefix + "k_proj.weight"]), head_dim), w[prefix + "k_norm.weight"], eps)
    return rope(key, positions), heads(F.linear(x, w[prefix + "v_proj.weight"]), head_dim)


def grouped_conv(x, delta, base, group):
    taps = base.shape[0]
    coefficients = base.float()[None, None] + delta.float().repeat_interleave(group, -1)
    out = coefficients[:, :, 0] * x.float()
    for tap in range(1, taps):
        shifted = F.pad(x.float()[:, :-tap], (0, 0, tap, 0))
        out = out + coefficients[:, :, tap] * shifted
    return out.to(x.dtype)


class Conv:

    def __init__(self, w, prefix, group):
        self.base, self.projection, self.group = w[prefix + "base_kernel"], w[prefix + "kernel_projection.weight"], group

    def prepare(self, x):
        taps = self.base.shape[1]
        coefficients = F.linear(x, self.projection).unflatten(-1, (2, taps, -1))
        return grouped_conv(x, coefficients[:, :, 0], self.base[0], self.group), coefficients[:, :, 1]

    def finish(self, x, coefficients):
        return grouped_conv(x, coefficients, self.base[1], self.group)


def attend(query, keys, values, allowed):
    repeat = query.shape[-2] // keys.shape[-2]
    keys, values = keys.repeat_interleave(repeat, -2), values.repeat_interleave(repeat, -2)
    scores = torch.einsum("rqhd,rkhd->rhqk", query.float(), keys.float()) * query.shape[-1] ** -0.5
    scores = scores.masked_fill(~allowed[:, None], float("-inf"))
    out = torch.einsum("rhqk,rkhd->rqhd", scores.softmax(-1), values.float())
    return out.to(query.dtype).flatten(-2)


def layer(w, index, x, residual, block_positions, context, allowed, rope, config):
    p, eps, dim, group = f"layers.{index}.", config["rms_norm_eps"], config["head_dim"], config["conv_group_size"]
    residual = x if residual is None else x + residual
    h = rms_norm(residual, w[p + "input_layernorm.weight"], eps)
    conv = Conv(w, p + "attention_conv.", group)
    h, coefficients = conv.prepare(h)
    a = p + "self_attn."
    query = rope(rms_norm(heads(F.linear(h, w[a + "q_proj.weight"]), dim), w[a + "q_norm.weight"], eps),
                 block_positions)
    key, value = context_kv(w, a, h, block_positions, rope, dim, eps)
    keys, values = torch.cat((context[0], key), 1), torch.cat((context[1], value), 1)
    h = conv.finish(F.linear(attend(query, keys, values, allowed), w[a + "o_proj.weight"]), coefficients)
    residual = h + residual
    h = rms_norm(residual, w[p + "post_attention_layernorm.weight"], eps)
    conv = Conv(w, p + "mlp_conv.", group)
    h, coefficients = conv.prepare(h)
    m = p + "mlp."
    h = F.linear(F.silu(F.linear(h, w[m + "gate_proj.weight"])) * F.linear(h, w[m + "up_proj.weight"]),
                 w[m + "down_proj.weight"])
    return conv.finish(h, coefficients), residual
