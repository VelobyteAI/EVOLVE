import tomllib
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from torch.nn import functional as F

from evolve.vendor.serving_adapter import contract, paged

from .drafter import DFlash2

STATE = "dflash2_context"


class Instance:
    def __init__(self, native):
        self.native = native

    def with_checkpoint(self, path):
        return type(self)(lambda: str(path))

    def attach(self, model, limits, page_tokens, device):
        return Served(
            DFlash2(self.native(), None, device, limits.model_len, {}), model, limits.pages(page_tokens)
        )


def published(folder):
    speculator = tomllib.loads((Path(__file__).parent / folder / "speculator.toml").read_text())[
        "speculator"
    ]
    return Instance(
        lambda: snapshot_download(
            speculator["checkpoint"], revision=speculator["revision"], local_files_only=True
        )
    )


class Served:
    def __init__(self, drafter, model, pages):
        drafter.bind(model.get_input_embeddings(), model.get_output_embeddings())
        self.drafter, self.pages, self.layers = drafter, pages, drafter.reads
        shape = (len(drafter.sliding), 2, drafter.kv_heads, drafter.head_dim)
        self.states = (contract.PagedState(STATE, shape, torch.bfloat16),)
        self.weights = drafter.w
        self.config = drafter.config

    def observe(self, state, hidden, positions, page, offset):
        paged.store(state[STATE], self.drafter.window_kv(hidden, positions), page, offset)

    def draft(self, state, table, last, context, width):
        window = paged.read(state[STATE], table, self.pages)
        valid = torch.arange(window.shape[1], device=context.device)[None, :] < context[:, None]
        hidden = self.drafter.draft(window, valid, last.long(), context.long() - 1)
        span = min(width, self.drafter.block_size - 1)
        drafts = F.pad(self.drafter.select(hidden, last, span), (0, width - span)).int()
        return drafts, torch.full_like(context, span)


(configuration,) = Path(__file__).parent.glob("*/speculator.toml")
factory = published(configuration.parent.name)
