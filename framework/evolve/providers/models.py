import re
from pathlib import Path

from ..library.data import identity, require


def scan_model():
    import torch

    class Scan(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = torch.nn.Embedding(64, 16)
            self.head = torch.nn.Linear(16, 64)

        def forward(self, ids):
            return self.head(torch.tanh(self.embed(ids).cumsum(1)))

    return Scan()


def wrap(model):
    import torch

    class CausalLogits(torch.nn.Module):
        def __init__(self, model):
            super().__init__()
            self.inner = model

        def forward(self, ids):
            return self.inner(input_ids=ids, use_cache=False).logits

    return CausalLogits(model)


def example(name="tiny-llama", *, seed=13):
    import torch

    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        if name == "tiny-scan":
            return scan_model().eval()
        require(name == "tiny-llama", "Use tiny-llama or tiny-scan")
        from transformers import AutoModelForCausalLM, LlamaConfig

        config = LlamaConfig(
            vocab_size=64,
            hidden_size=32,
            intermediate_size=64,
            num_hidden_layers=1,
            num_attention_heads=2,
            num_key_value_heads=1,
            max_position_embeddings=256,
            use_cache=False,
            attn_implementation="eager",
        )
        return wrap(AutoModelForCausalLM.from_config(config)).eval()


def load_transformer(source, *, revision, offline=True, attention="eager"):
    require(attention in ("eager", "sdpa"), "Unknown attention implementation")
    from transformers import AutoModelForCausalLM

    local = Path(source).is_dir()
    if not local:
        require(
            isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision),
            "Supply an immutable Hub commit",
        )
    model = AutoModelForCausalLM.from_pretrained(
        source,
        revision=None if local else revision,
        local_files_only=offline or local,
        use_safetensors=True,
        trust_remote_code=False,
        attn_implementation=attention,
    )
    return (
        wrap(model).eval(),
        model.config,
        identity(
            [revision, model.config.to_json_string(use_diff=False)]
            + ([attention] if attention != "eager" else [])
        ),
    )


def _target(model, *, cache="prefix", **options):
    if cache == "prefix" and hasattr(model, "inner"):
        from .causal import CausalStep

        return CausalStep(model, **options)
    if cache in ("prefix", "uncached"):
        from .tensor import TensorStep

        return TensorStep(model, **options)
    if cache == "paged":
        from .paged import PagedStep

        return PagedStep(model, **options)
    if cache == "graph":
        from .graphed import GraphedStep

        return GraphedStep(model, **options)
    if cache == "packed":
        from .packed import PackedStep

        return PackedStep(model, **options)
    if cache == "batched":
        from .batched import BatchedStep

        return BatchedStep(model, **options)
    from .cached import CachedStep

    return CachedStep(model, transfer=cache, **options)


def from_transformers(
    source,
    *,
    revision=None,
    offline=True,
    device="cpu",
    capacity=8,
    context=None,
    attention="eager",
    **options,
):
    model, config, key = load_transformer(source, revision=revision, offline=offline, attention=attention)
    max_context = getattr(config, "max_position_embeddings", None)
    require(context or max_context, "Declare a context limit")
    if max_context and context:
        require(context <= max_context, "Context exceeds model declaration")
    return _target(
        model,
        device=device,
        name="transformers",
        revision=key,
        capacity=capacity,
        vocabulary=config.vocab_size,
        context=context or max_context,
        **options,
    )


def tiny(name="tiny-llama", *, device="cpu", seed=13, capacity=8, context=128, **options):
    require(context <= 256, "Example context exceeds model limit")
    require(name == "tiny-llama" or options.get("cache", "prefix") == "prefix", "Scan uses prefix state")
    if name == "tiny-state":
        from .stateful import example as recurrent

        options.pop("cache", None)
        return recurrent(seed=seed, device=device, capacity=capacity, context=context, **options)
    return _target(
        example(name, seed=seed),
        name=name,
        revision=f"example-v1-{seed}",
        device=device,
        vocabulary=64,
        context=context,
        capacity=capacity,
        **options,
    )
