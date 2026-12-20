import torch
from transformers import Qwen3Config, Qwen3ForCausalLM

from evolve.vendor.serving_adapter import contract
from evolve.vendor.serving_adapter.program import Program, settings
from evolve.vendor.speculators.served import SPECULATORS

PLACEMENTS = ("checkpoint", "fused")


def placement(config, parameters):
    padded = config.intermediate_size + parameters.get("pad", 0)
    weights = {
        "model.embed_tokens.weight": ["source", "model.embed_tokens.weight"],
        "model.norm.weight": ["source", "model.norm.weight"],
        "lm_head.weight": [
            "source",
            "model.embed_tokens.weight" if config.tie_word_embeddings else "lm_head.weight",
        ],
    }
    for layer in range(config.num_hidden_layers):
        p = f"model.layers.{layer}."
        names = [
            p + name
            for name in (
                "input_layernorm.weight",
                "post_attention_layernorm.weight",
                "self_attn.q_norm.weight",
                "self_attn.k_norm.weight",
                "self_attn.o_proj.weight",
                "self_attn.q_proj.weight",
                "self_attn.k_proj.weight",
                "self_attn.v_proj.weight",
            )
        ]
        weights.update({name: ["source", name] for name in names})
        rows = {
            name: _padded(["source", p + f"mlp.{name}_proj.weight"], 0, padded, config)
            for name in ("gate", "up")
        }
        weights[p + "mlp.down_proj.weight"] = _padded(
            ["source", p + "mlp.down_proj.weight"], 1, padded, config
        )
        if parameters.get("placement", PLACEMENTS[0]) == "fused":
            for name in ("q", "k", "v"):
                del weights[p + f"self_attn.{name}_proj.weight"]
            weights[p + "self_attn.qkv_proj.weight"] = [
                "cat",
                0,
                [["source", p + f"self_attn.{name}_proj.weight"] for name in ("q", "k", "v")],
            ]
            weights[p + "mlp.gate_up_proj.weight"] = ["cat", 0, [rows["gate"], rows["up"]]]
        else:
            weights.update({p + f"mlp.{name}_proj.weight": expr for name, expr in rows.items()})
    return weights


def _padded(expr, axis, size, config):
    return expr if size == config.intermediate_size else ["pad", axis, size, expr]


def _views(config):
    sizes = [
        config.num_attention_heads * config.head_dim,
        config.num_key_value_heads * config.head_dim,
        config.num_key_value_heads * config.head_dim,
    ]

    def views(placed):
        out = {}
        for name, value in placed.items():
            if name.endswith("self_attn.qkv_proj.weight"):
                prefix = name.removesuffix("qkv_proj.weight")
                out.update(
                    zip((prefix + f"{part}_proj.weight" for part in "qkv"), value.split(sizes), strict=True)
                )
            elif name.endswith("mlp.gate_up_proj.weight"):
                prefix = name.removesuffix("gate_up_proj.weight")
                out.update(
                    zip(
                        (prefix + "gate_proj.weight", prefix + "up_proj.weight"),
                        value.chunk(2),
                        strict=True,
                    )
                )
            else:
                out[name] = value
        return out

    return views


def unloaded(config, pad):
    from copy import copy

    config = copy(config)
    config.intermediate_size += pad
    with torch.device("meta"):
        model = Qwen3ForCausalLM(config)
    position = model.model.rotary_emb
    model.model.rotary_emb = type(position)(config=config)
    return model


def configuration(checkpoint):
    import json
    from pathlib import Path

    if json.loads((Path(checkpoint) / "config.json").read_text()).get("model_type") != "qwen3":
        raise ValueError("Expected a Qwen3 checkpoint")
    return Qwen3Config.from_pretrained(checkpoint, local_files_only=True)


def parameters(checkpoint):
    config = configuration(checkpoint)
    return settings(
        config.max_position_embeddings,
        {
            "placement": dict(kind="str", choices=list(PLACEMENTS), default=PLACEMENTS[0], restart=False),
            "pad": dict(kind="int", min=0, max=config.intermediate_size, restart=False),
        },
    )


def program(checkpoint, limits, cases, device, parameters, drafters=SPECULATORS):
    config = configuration(checkpoint)
    pages = contract.Paged(
        "kv",
        config.num_hidden_layers,
        parameters["page_tokens"],
        config.num_key_value_heads,
        config.head_dim,
        torch.bfloat16,
    )
    served = Program(
        lambda c: unloaded(c, parameters.get("pad", 0)),
        config,
        limits,
        cases,
        device,
        parameters,
        paged_spec=pages,
        placement=placement(config, parameters),
        views=_views(config),
        drafters=drafters,
    )
    served.append_only = True
    return served


program.parameters = parameters
program.placement = placement
