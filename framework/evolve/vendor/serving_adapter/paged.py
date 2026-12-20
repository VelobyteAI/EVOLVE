from dataclasses import dataclass

import torch


@dataclass(frozen=True)
class Pages:
    kv: list
    page: torch.Tensor
    offset: torch.Tensor
    table: torch.Tensor
    pages: int
    positions: torch.Tensor = None
    valid: torch.Tensor = None
    state: dict = None
    page_tokens: int = 0

    @property
    def context(self):
        return self.pages * self.page_tokens


def locate(block_table, positions, valid, page_tokens):
    page = torch.gather(block_table, 1, torch.where(valid, positions // page_tokens, 0).long())
    page = torch.where(valid, page, 0)
    offset = torch.where(valid, positions % page_tokens, 0)
    return page.long(), offset.long()


def write(cache, key, value, page, offset):
    kv = torch.cat((key, value), -1).flatten(0, 1).to(cache.dtype)
    heads = torch.arange(kv.shape[1], device=cache.device)[None, :]
    cache.index_put_((page.flatten()[:, None], heads, offset.flatten()[:, None]), kv)


def gather(cache, block_table, pages):
    entries = cache[block_table[:, :pages].long()].transpose(2, 3).flatten(1, 2)
    dim = entries.shape[-1] // 2
    return entries[..., :dim], entries[..., dim:]


def store(state, value, page, offset):
    state[page.flatten(), offset.flatten()] = value.flatten(0, 1).to(state.dtype)


def read(state, block_table, pages):
    return state[block_table[:, :pages].long()].flatten(1, 2)


def place(pages, positions, valid):
    return locate(pages.table, positions.clamp_min(0), valid, pages.page_tokens)


def indexable(value):
    return value.view(torch.uint8) if value.element_size() == 1 else value


def put(state, slot, values, where):
    page, offset = where
    payload = values.flatten(0, page.dim() - 1).to(state.dtype)
    indexable(state)[page.flatten(), offset.flatten(), slot] = indexable(payload)


def get(state, slot, where):
    page, offset = where
    source = indexable(state)
    result = source[page, offset, slot]
    return result if source is state else result.view(state.dtype)


def window(pages, positions, width):
    seen = positions[..., None] - (width - 1) + torch.arange(width, device=positions.device)
    usable = (seen >= 0) & pages.valid[..., None]
    flat = place(pages, seen.flatten(1), usable.flatten(1))
    return tuple(part.view(seen.shape) for part in flat), usable


def entries(pages, count):
    rows = pages.table.shape[0]
    index = torch.arange(count, device=pages.table.device).expand(rows, count)
    return place(pages, index, torch.ones_like(index, dtype=torch.bool))
