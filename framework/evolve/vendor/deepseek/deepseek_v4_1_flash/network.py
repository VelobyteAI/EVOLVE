from types import SimpleNamespace

import torch
import torch.nn.functional as F
from torch import nn

from evolve.vendor.building_blocks.experts import Expert, MoE
from evolve.vendor.building_blocks.layers import RMSNorm, parameter

from . import mhc
from .attention import Attention
from .engram import Engram, Hashing


class Gate(nn.Module):

    def __init__(self, config):
        super().__init__()
        self.topk, self.scale = config.num_experts_per_tok, config.routed_scaling_factor
        self.weight = parameter((config.n_routed_experts, config.hidden_size), torch.bfloat16)
        self.bias = parameter((config.n_routed_experts,), torch.float32)

    def forward(self, x):
        scores = F.softplus(F.linear(x.float(), self.weight.float())).sqrt()
        indices = (scores + self.bias).topk(self.topk, dim=-1)[1]
        weights = scores.gather(1, indices)
        if self.topk > 1:
            weights = weights / (weights.sum(dim=-1, keepdim=True) + 1e-20)
        return weights * self.scale, indices


def _moe(config):
    dim, inner, limit = config.hidden_size, config.moe_intermediate_size, config.swiglu_limit
    block = config.quantization_block
    experts = [Expert(dim, inner, "fp4", limit, block) for _ in range(config.n_routed_experts)]
    return MoE(Gate(config), experts, Expert(dim, inner, "fp8", limit, block))


class Block(nn.Module):

    def __init__(self, config, layer):
        super().__init__()
        self.eps, self.hc = config.rms_norm_eps, config.hc_mult
        self.iterations, self.hc_eps = config.hc_sinkhorn_iters, config.hc_eps
        self.attn, self.ffn = Attention(config, layer), _moe(config)
        self.engram = Engram(config, layer) if layer in config.engram_layer_ids else None
        self.attn_norm = RMSNorm(config.hidden_size, self.eps)
        self.ffn_norm = RMSNorm(config.hidden_size, self.eps)
        mix, width = (2 + self.hc) * self.hc, self.hc * config.hidden_size
        for part in ("attn", "ffn"):
            setattr(self, f"hc_{part}_fn", parameter((mix, width), torch.float32))
            setattr(self, f"hc_{part}_base", parameter((mix,), torch.float32))
            setattr(self, f"hc_{part}_scale", parameter((3,), torch.float32))

    def mixes(self, x, part):
        x = x.flatten(2).float()
        mixes = F.linear(x, getattr(self, f"hc_{part}_fn")) * torch.rsqrt(x.square().mean(-1, keepdim=True) + self.eps)
        return mhc.sinkhorn(mixes, getattr(self, f"hc_{part}_scale"), getattr(self, f"hc_{part}_base"), self.hc,
                            self.iterations, self.hc_eps)

    def forward(self, x, pre_mix, positions, pages, shared):
        residual = x
        attn_pre, post, comb = self.mixes(x, "attn")
        out = self.attn(self.attn_norm(mhc.collapse(x, pre_mix)), positions, pages, shared)
        x = mhc.expand(out, residual, post, comb)
        residual = x
        ffn_pre, post, comb = self.mixes(x, "ffn")
        out = self.ffn(self.ffn_norm(mhc.collapse(x, attn_pre)))
        return mhc.expand(out, residual, post, comb), ffn_pre


class Backbone(nn.Module):

    def __init__(self, config, lookup):
        super().__init__()
        self.hc = config.hc_mult
        self.embed = nn.Embedding(config.vocab_size, config.hidden_size, device="meta", dtype=torch.bfloat16)
        self.embed.weight.requires_grad_(False)
        self.layers = nn.ModuleList(Block(config, layer) for layer in range(config.num_hidden_layers))
        self.norm = RMSNorm(config.hidden_size, config.rms_norm_eps)
        self.hashing = Hashing(config, lookup) if config.engram_layer_ids else None
        self.query_chunk = None

    def forward(self, input_ids, position_ids, pages, output_hidden_states=False, **_):
        x = self.embed(input_ids).unsqueeze(2).repeat(1, 1, self.hc, 1)
        pre_mix = torch.zeros(*x.shape[:3], dtype=torch.float32, device=x.device)
        pre_mix[..., 0] = 1.0
        hashes = self.hashing(position_ids, pages) if self.hashing is not None else None
        shared = dict(query_chunk=self.query_chunk)
        states = [] if output_hidden_states else None
        for layer in self.layers:
            if layer.engram is not None:
                x = layer.engram(x, hashes)
            if states is not None:
                states.append(x.mean(2))
            x, pre_mix = layer(x, pre_mix, position_ids, pages, shared)
        out = self.norm(mhc.collapse(x, pre_mix))
        if states is not None:
            states.append(out)
            return SimpleNamespace(last_hidden_state=out, hidden_states=tuple(states))
        return SimpleNamespace(last_hidden_state=out)


class Head(nn.Module):

    def __init__(self, config):
        super().__init__()
        self.weight = parameter((config.vocab_size, config.hidden_size), torch.bfloat16)

    def forward(self, x):
        return F.linear(x.float(), self.weight.float())


class DeepseekV41(nn.Module):

    def __init__(self, config):
        super().__init__()
        self.model, self.lm_head = Backbone(config, config.token_map), Head(config)

    def get_input_embeddings(self):
        return self.model.embed
