import numpy as np
import torch
from sympy import isprime
from torch import nn

from evolve.vendor.building_blocks.layers import Linear, parameter
from evolve.vendor.serving_adapter import paged


def _primes(config):
    found, seen = [], set()
    for _ in config.engram_layer_ids:
        per_ngram = []
        for _ in range(config.engram_max_ngram_size - 1):
            sizes, current = [], config.engram_vocab_size - 1
            for _ in range(config.engram_n_heads):
                current += 1
                while not isprime(current) or current in seen:
                    current += 1
                seen.add(current)
                sizes.append(current)
            per_ngram.append(sizes)
        found.append(per_ngram)
    return found


def _multipliers(config, vocab):
    bound = max(1, (np.iinfo(np.int64).max // vocab) // 2)
    rows = [np.random.default_rng(10007 * layer).integers(0, bound, size=(config.engram_max_ngram_size,),
                                                         dtype=np.int64) * 2 + 1
            for layer in config.engram_layer_ids]
    return torch.tensor(np.stack(rows))


def token_map(tokenizer):
    from tokenizers import Regex, normalizers
    sentinel = ""
    normalizer = normalizers.Sequence([
        normalizers.NFKC(), normalizers.NFD(), normalizers.StripAccents(), normalizers.Lowercase(),
        normalizers.Replace(Regex(r"[ \t\r\n]+"), " "), normalizers.Replace(Regex(r"^ $"), sentinel),
        normalizers.Strip(), normalizers.Replace(sentinel, " ")])
    backend, keys, lookup = tokenizer.backend_tokenizer, {}, [0] * len(tokenizer)
    for token in range(len(tokenizer)):
        text = backend.decode([token], skip_special_tokens=False)
        if "�" in text:
            key = backend.id_to_token(token)
        else:
            key = normalizer.normalize_str(text) or text
        lookup[token] = keys.setdefault(key, len(keys))
    return lookup, len(keys)


class Hashing(nn.Module):

    def __init__(self, config, lookup):
        super().__init__()
        mapping, vocab = lookup
        if vocab != config.engram_compressed_vocab_size:
            raise ValueError(f"The tokenizer compresses to {vocab} ids; the engram tables were hashed over "
                             f"{config.engram_compressed_vocab_size}")
        primes = _primes(config)
        flat = [[prime for sizes in layer for prime in sizes] for layer in primes]
        self.size = config.engram_max_ngram_size
        self.register_buffer("primes", torch.tensor(primes), persistent=False)
        self.register_buffer("offsets", torch.tensor(np.array([np.cumsum([0, *sizes[:-1]]) for sizes in flat])),
                             persistent=False)
        self.register_buffer("multipliers", _multipliers(config, vocab), persistent=False)
        self.register_buffer("lookup", torch.tensor(mapping), persistent=False)
        self.pad = mapping[config.engram_pad_token_id]

    def forward(self, positions, pages):
        tokens, blocked = [], torch.zeros_like(positions, dtype=torch.bool)
        for shift in range(self.size):
            earlier = positions - shift
            blocked = blocked | (earlier < 0)
            where = paged.place(pages, earlier, pages.valid & ~blocked)
            source = self.lookup[pages.state["history"][where].long()]
            tokens.append(torch.where(blocked, self.pad, source))
        products = torch.stack(tokens, -1).unsqueeze(2) * self.multipliers
        rolling, hashes = products[..., 0], []
        for size in range(1, self.size):
            rolling = torch.bitwise_xor(rolling, products[..., size])
            hashes.append(rolling.unsqueeze(-1) % self.primes[:, size - 1])
        return torch.cat(hashes, -1) + self.offsets


class Table(nn.Module):

    def __init__(self, rows, dim, block):
        super().__init__()
        self.block = block
        self.weight = parameter((rows, dim), torch.float8_e4m3fn)
        self.scale = parameter((rows, dim // block), torch.float8_e8m0fnu)

    def forward(self, index):
        values = self.weight[index].float().unflatten(-1, (-1, self.block))
        return (values * self.scale[index].float().unsqueeze(-1)).flatten(-2).to(torch.bfloat16)


class Engram(nn.Module):

    def __init__(self, config, layer):
        super().__init__()
        position = list(config.engram_layer_ids).index(layer)
        self.position, self.dim, self.hc, self.eps = position, config.hidden_size, config.hc_mult, config.rms_norm_eps
        columns = (config.engram_max_ngram_size - 1) * config.engram_n_heads
        block = config.quantization_block
        self.embed = Table(config.engram_num_embeddings[position], config.engram_head_dim, block)
        self.wkv = Linear(columns * config.engram_head_dim, self.dim * (self.hc + 1), block=block)
        self.q_weight = parameter((self.hc, self.dim), torch.bfloat16)
        self.k_weight = parameter((self.hc, self.dim), torch.bfloat16)

    def forward(self, x, hashes):
        kv = self.wkv(self.embed(hashes[:, :, self.position]).flatten(-2))
        key, value = kv.split([self.hc * self.dim, self.dim], dim=-1)
        key = key.float().unflatten(-1, (self.hc, self.dim))
        weight = self.q_weight.float() * self.k_weight.float()
        h = x.float()
        rstd = torch.rsqrt(h.square().mean(-1) + self.eps) * torch.rsqrt(key.square().mean(-1) + self.eps)
        dot = (h * weight * key).sum(-1) * rstd * self.dim ** -0.5
        gate = torch.sigmoid(torch.copysign(dot.abs().clamp_min(1e-6).sqrt(), dot))
        return (h + gate.unsqueeze(-1) * value.float().unsqueeze(-2)).to(x.dtype)
