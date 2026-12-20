from transformers import AttentionInterface

from evolve.vendor.building_blocks.attention import grouped_query_attention

from . import paged

NAME = "evolve_vendor_paged_v1"


def attend(module, query, key, value, attention_mask, scaling, pages=None, **kwargs):
    cache = pages.kv[module.layer_idx]
    paged.write(cache, key.transpose(1, 2), value.transpose(1, 2), pages.page, pages.offset)
    keys, values = paged.gather(cache, pages.table, pages.pages)
    return grouped_query_attention(query, keys, values, attention_mask, scaling), None


existing = AttentionInterface()
if NAME in existing and existing[NAME] is not attend:
    raise ValueError("Vendor attention adapter name in use")
AttentionInterface.register(NAME, attend)
