"""An explicit storage realization for compatible full-attention DynamicCache models."""

import sys
from dataclasses import replace

from ..library.data import identity, require
from ..runtime.contract import State
from .causal import CausalStep


class CachedStep(CausalStep):
    """Keep committed keys and values between calls, opaque to the engine."""

    def __init__(self, *args, transfer="copy", **kwargs):
        import torch
        from transformers.cache_utils import DynamicLayer

        super().__init__(*args, **kwargs)
        require(transfer in ("copy", "reconstruct"), "Unknown KV transfer strategy")
        self.transfer = transfer
        with torch.inference_mode():
            _, cache = self._target((0, 1, 2), None)
            require(
                all(type(layer) is DynamicLayer for layer in cache.layers),
                "Expected full attention DynamicLayer",
            )
            sample = self._tensors(cache)
            require(
                sample and all(t.shape == sample[0].shape and t.dtype == sample[0].dtype for t in sample),
                "Mixed KV layouts need a different adapter",
            )
            require(
                sample[0].ndim == 4 and sample[0].shape[0] == 1 and sample[0].shape[2] == 3,
                "Unsupported KV layout",
            )
            self.shape = (len(sample), sample[0].shape[1], sample[0].shape[-1])
            self.dtype = sample[0].dtype
            self.stride = sample[0].element_size() * self.shape[1] * self.shape[2]
            self._target((1,), self._cache(sample))
        stride = 4 + (self.shape[0] * self.stride if transfer == "copy" else 0)
        maximum = 8 + self.contract.context * stride
        require(maximum <= 2**30, "Cache exceeds 1 GiB. Select --context or --cache reconstruct.")
        self.contract = replace(
            self.contract,
            states=(*self.contract.states, State("kv", "full-attention.v2", transfer=transfer)),
            max_transfer_bytes=maximum,
            transfer_format=(
                self.contract.transfer_format
                if transfer == "reconstruct"
                else identity(["full-attention.v2", self.shape, str(self.dtype), sys.byteorder])
            ),
        )

    @staticmethod
    def _tensors(cache):
        return tuple(x for layer in cache.layers for x in (layer.keys, layer.values))

    @staticmethod
    def _cache(tensors):
        from transformers import DynamicCache

        return DynamicCache(ddp_cache_data=tuple(zip(tensors[::2], tensors[1::2], strict=True)))

    def _resume(self, state):
        # Each append writes a new cache. The old handle remains usable by the caller.
        return self._cache(state.tensors)

    def _retain(self, cache, length):
        tensors = self._tensors(cache)
        count, heads, size = self.shape
        require(
            len(tensors) == count
            and all(tuple(t.shape) == (1, heads, length, size) and t.dtype == self.dtype for t in tensors),
            "Unexpected cache extent",
        )
        return tensors

    def _export(self, state):
        import torch

        header = super()._export(state)
        if self.transfer == "reconstruct":
            return header
        return header + b"".join(
            t.contiguous().view(torch.uint8).cpu().numpy().tobytes() for t in state.tensors
        )

    def _recover(self, payload, history, prompt_length, token):
        import torch

        if self.transfer == "reconstruct":
            return super()._recover(payload, history, prompt_length, token)
        count, heads, size = self.shape
        require(len(payload) == count * self.stride * len(history), "Cache length mismatch")
        data = torch.frombuffer(bytearray(payload), dtype=self.dtype)
        tensors = tuple(data.reshape(count, 1, heads, len(history), size).to(self.device).unbind())
        return self._cache(tensors)

    def installation(self):
        return {**super().installation(), "provider": "full-attention.v2", "transfer": self.transfer}
