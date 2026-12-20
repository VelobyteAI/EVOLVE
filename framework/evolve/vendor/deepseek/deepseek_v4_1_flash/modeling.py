import json
from functools import cache
from pathlib import Path
from types import SimpleNamespace

import torch

from evolve.vendor.serving_adapter import contract
from evolve.vendor.serving_adapter.program import Program, settings

from .cache import Layout
from .engram import token_map
from .network import DeepseekV41

PLACEMENTS = ("checkpoint",)
REFERENCE = "deepseek-ai/DeepSeek-V4.1-Flash@314113f8a7dadb388215396ba5fbee2c610a04d6:inference/"


@cache
def _lookup(checkpoint):
    from transformers import AutoTokenizer
    return token_map(AutoTokenizer.from_pretrained(checkpoint, local_files_only=True))


def configuration(checkpoint):
    raw = json.loads((Path(checkpoint) / "config.json").read_text())
    text = dict(raw.get("text_config", raw))
    text["compress_ratios"] = list(text["compress_ratios"][:text["num_hidden_layers"]])
    config = SimpleNamespace(**text)
    rows, columns = raw["quantization_config"]["weight_block_size"]
    if rows != columns:
        raise ValueError(f"DeepSeek's reference quantizes in square groups, not {rows}x{columns}")
    config.quantization_block = columns
    config.token_map = _lookup(str(checkpoint)) if config.engram_layer_ids else None
    return config


def _source(target):
    return "head.weight" if target == "lm_head.weight" else target.removeprefix("model.")


@cache
def _targets(checkpoint):
    with torch.device("meta"):
        model = DeepseekV41(configuration(checkpoint))
    return {name: value.dtype for name, value in model.named_parameters()}


def placement(checkpoint):
    return {target: ["source", _source(target)] for target in _targets(str(checkpoint))}


def dtypes(checkpoint):
    return {_source(target): dtype for target, dtype in _targets(str(checkpoint)).items()}


def parameters(checkpoint):
    config = configuration(checkpoint)
    return settings(config.max_position_embeddings, {
        "placement": dict(kind="str", choices=list(PLACEMENTS), default=PLACEMENTS[0], restart=True),
        "query_chunk": dict(kind="int", min=1, max=config.max_position_embeddings, restart=True),
    })


def program(checkpoint, limits, cases, device, parameters):
    config = configuration(checkpoint)
    pages = contract.Paged("kv", 0, parameters["page_tokens"], 1, config.head_dim, torch.bfloat16)
    served = Program(DeepseekV41, config, limits, cases, device, parameters, paged_spec=pages,
                     placement=placement(checkpoint), states=Layout(config).states(), weight_dtype=dtypes(checkpoint),
                     implementation=None)
    served.model.model.query_chunk = parameters["query_chunk"]
    return served


program.parameters = parameters
