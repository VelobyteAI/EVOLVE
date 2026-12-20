import math

import torch
import torch.nn.functional as F
from torch import nn

from evolve.vendor.building_blocks import quantized
from evolve.vendor.building_blocks.attention import attention_with_sink
from evolve.vendor.building_blocks.layers import Linear, RMSNorm, parameter
from evolve.vendor.building_blocks.rope import frequencies, rope_tail
from evolve.vendor.serving_adapter import paged


def _latest(layers, layer):
    found = [source for source in layers if source <= layer]
    return layers.index(found[-1]) if found else None


def candidate_blocks(scores, lengths, count, size):
    width = scores.shape[-1]
    blocks = F.pad(scores, (0, -width % size), value=-math.inf).unflatten(-1, (-1, size)).amax(-1)
    last = (lengths - 1) // size
    blocks = blocks.masked_fill(torch.arange(blocks.shape[-1], device=scores.device) == last, math.inf)
    top = blocks.topk(min(count, blocks.shape[-1]), dim=-1)
    keep = torch.zeros_like(blocks, dtype=torch.bool).scatter_(-1, top.indices, top.values > -math.inf)
    return keep.repeat_interleave(size, dim=-1)[..., :width]


class Compressor(nn.Module):

    def __init__(self, config, layer):
        super().__init__()
        self.ratio, dim = config.compress_ratios[layer], config.head_dim
        pooled = self.ratio > 1
        self.wkv = Linear(config.hidden_size, dim, "bf16", torch.float32 if pooled else None)
        self.wgate = Linear(config.hidden_size, dim, "bf16", torch.float32) if pooled else None
        self.norm = RMSNorm(dim, config.rms_norm_eps)

    def forward(self, x, positions, pages, slot):
        if self.ratio == 1:
            return self.norm(self.wkv(x))
        state = pages.state["pooling"]
        projected = torch.stack((self.wkv(x), self.wgate(x)), -2)
        paged.put(state, slot, projected, (pages.page, pages.offset))
        members = (positions // self.ratio * self.ratio)[..., None] + torch.arange(self.ratio, device=x.device)
        known = pages.valid[..., None] & (members <= positions[..., None])
        group = paged.get(state, slot, paged.place(pages, members.flatten(1), known.flatten(1)))
        group = group.view(*members.shape, 2, -1)
        pooled = (group[..., 0, :] * group[..., 1, :].softmax(dim=2)).sum(dim=2)
        return self.norm(pooled.to(x.dtype))


class Indexer(nn.Module):

    def __init__(self, config, layer, owns):
        super().__init__()
        self.heads, self.dim, self.topk = config.index_n_heads, config.index_head_dim, config.index_topk
        self.ratio, self.rope = config.compress_ratios[layer], config.qk_rope_head_dim
        self.candidate_source = layer == config.candidate_source_layer_id
        self.uses_candidates = 0 <= config.candidate_source_layer_id < layer
        self.blocks, self.block_size = config.candidate_topk_blocks, config.candidate_block_size
        self.block = config.quantization_block
        self.wq_b = Linear(config.q_lora_rank, self.heads * self.dim, block=self.block)
        self.weights_proj = Linear(config.hidden_size, self.heads, "bf16")
        if owns:
            self.wk = Linear(config.head_dim, self.dim, "bf16")
            self.k_norm = RMSNorm(self.dim, config.rms_norm_eps)

    def keys(self, latent, positions, freqs):
        key = rope_tail(self.k_norm(self.wk(latent)), positions, freqs, self.rope)
        return quantized.fp4_quantize(key, self.block, torch.float8_e8m0fnu)

    def forward(self, x, qr, positions, pages, slot, freqs, shared):
        count = pages.context // self.ratio
        where = paged.entries(pages, count)
        keys = quantized.fp4_dequantize(paged.get(pages.state["index"], slot, where),
                                        paged.get(pages.state["index_scale"], slot, where), self.block)
        query = self.wq_b(qr).unflatten(-1, (self.heads, self.dim))
        query = quantized.fp4_fake(rope_tail(query, positions, freqs, self.rope), self.block,
                                   torch.float8_e8m0fnu)
        weights = self.weights_proj(x) * (self.dim ** -0.5 * self.heads ** -0.5)
        lengths = ((positions + 1) // self.ratio)[..., None]
        entry = torch.arange(count, device=x.device)
        scores = []
        chunk = shared["query_chunk"]
        for start in range(0, x.shape[1], chunk):
            part = slice(start, start + chunk)
            score = torch.einsum("bshd,btd->bsht", query[:, part], keys)
            scores.append((score.relu_() * weights[:, part].unsqueeze(-1)).sum(dim=2))
        score = torch.cat(scores, 1).masked_fill(entry >= lengths, -math.inf)
        if self.candidate_source:
            shared["candidates"] = candidate_blocks(score, lengths, self.blocks, self.block_size)
        elif self.uses_candidates:
            score = score.masked_fill(~shared["candidates"], -math.inf)
        chosen = score.topk(min(self.topk, count), dim=-1, sorted=False).indices.sort(dim=-1).values
        return torch.where(chosen < lengths, chosen, -1)


class Attention(nn.Module):

    def __init__(self, config, layer):
        super().__init__()
        self.layer, self.heads, self.head_dim = layer, config.num_attention_heads, config.head_dim
        self.rope, self.window, self.groups = config.qk_rope_head_dim, config.sliding_window, config.o_groups
        self.o_rank, self.ratio = config.o_lora_rank, config.compress_ratios[layer]
        sources, indexed = config.kv_source_layer_ids, config.index_source_layer_ids
        owners = [source for source in sources if source in indexed]
        self.attn_sink = parameter((self.heads,), torch.float32)
        self.block = block = config.quantization_block
        self.wq_a = Linear(config.hidden_size, config.q_lora_rank, block=block)
        self.q_norm = RMSNorm(config.q_lora_rank, config.rms_norm_eps)
        self.wq_b = Linear(config.q_lora_rank, self.heads * self.head_dim, block=block)
        self.wkv = Linear(config.hidden_size, self.head_dim, block=block)
        self.kv_norm = RMSNorm(self.head_dim, config.rms_norm_eps)
        self.wo_a = Linear(self.heads * self.head_dim // self.groups, self.groups * self.o_rank, block=block)
        self.wo_b = Linear(self.groups * self.o_rank, config.hidden_size, block=block)
        self.compressor = Compressor(config, layer) if layer in sources else None
        self.indexer = Indexer(config, layer, layer in owners) if self.ratio and layer in indexed else None
        self.source = _latest(list(sources), layer) if self.ratio else None
        self.index_slot = _latest(owners, layer) if self.indexer is not None else None
        pooled = [source for source in sources if config.compress_ratios[source] > 1]
        self.pooled_slot = pooled.index(layer) if layer in pooled else None
        self.freqs = frequencies(*_rope(config, self.ratio))

    def forward(self, x, positions, pages, shared):
        here = (pages.page, pages.offset)
        qr = self.q_norm(self.wq_a(x))
        query = rope_tail(self.wq_b(qr).unflatten(-1, (self.heads, self.head_dim)), positions, self.freqs,
                          self.rope)
        kv = rope_tail(self.kv_norm(self.wkv(x)), positions, self.freqs, self.rope)
        codes, scale = quantized.fp8_quantize(kv, self.block)
        paged.put(pages.state["window"], self.layer, codes, here)
        paged.put(pages.state["window_scale"], self.layer, scale, here)
        seen, usable = paged.window(pages, positions, self.window)
        keys = [quantized.fp8_dequantize(paged.get(pages.state["window"], self.layer, seen),
                                         paged.get(pages.state["window_scale"], self.layer, seen), self.block)]
        masks = [usable]
        if self.ratio:
            chosen = self._compressed(x, qr, positions, pages, shared)
            where = paged.place(pages, chosen.flatten(1), (chosen >= 0).flatten(1))
            where = tuple(part.view(chosen.shape) for part in where)
            keys.append(quantized.fp4_dequantize(paged.get(pages.state["compressed"], self.source, where),
                                                 paged.get(pages.state["compressed_scale"], self.source, where), 16))
            masks.append(chosen >= 0)
        out = self._attend(query, torch.cat(keys, 2), torch.cat(masks, 2), shared["query_chunk"])
        out = rope_tail(out, positions, self.freqs, self.rope, inverse=True)
        out = quantized.fp8_fake(out.flatten(2).unflatten(-1, (self.groups, -1)), self.block)
        wo_a = self.wo_a.dense().view(self.groups, self.o_rank, -1)
        return self.wo_b(torch.einsum("bsgd,grd->bsgr", out, wo_a).flatten(2))

    def _compressed(self, x, qr, positions, pages, shared):
        if self.compressor is not None:
            latent = self.compressor(x, positions, pages, self.pooled_slot)
            entry = positions // self.ratio
            done = pages.valid & ((positions + 1) % self.ratio == 0)
            target = paged.place(pages, entry, done)
            if self.indexer is not None and hasattr(self.indexer, "wk"):
                packed, scale = self.indexer.keys(latent, entry * self.ratio, self.freqs)
                paged.put(pages.state["index"], self.index_slot, packed, target)
                paged.put(pages.state["index_scale"], self.index_slot, scale, target)
            latent = rope_tail(latent, entry * self.ratio, self.freqs, self.rope)
            packed, scale = quantized.fp4_quantize(latent, 16, torch.float8_e4m3fn)
            paged.put(pages.state["compressed"], self.source, packed, target)
            paged.put(pages.state["compressed_scale"], self.source, scale, target)
        if self.indexer is not None:
            shared["topk"] = self.indexer(x, qr, positions, pages, self.index_slot, self.freqs, shared)
        return shared["topk"]

    def _attend(self, query, keys, usable, chunk):
        rows, tokens = query.shape[:2]
        out = []
        for start in range(0, tokens, chunk):
            part = slice(start, start + chunk)
            result = attention_with_sink(query[:, part].flatten(0, 1), keys[:, part].flatten(0, 1),
                                         usable[:, part].flatten(0, 1), self.attn_sink, self.head_dim ** -0.5)
            out.append(result.view(rows, -1, self.heads, self.head_dim))
        return torch.cat(out, 1)


def _rope(config, ratio):
    scaling = config.rope_scaling or {}
    if ratio:
        return (config.qk_rope_head_dim, scaling.get("original_max_position_embeddings", 0),
                config.compress_rope_theta, scaling.get("factor", 1), scaling.get("beta_fast", 32),
                scaling.get("beta_slow", 1))
    return config.qk_rope_head_dim, 0, config.rope_theta, scaling.get("factor", 1), 32, 1
