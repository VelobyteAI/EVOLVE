import re
from pathlib import Path

from ..library.data import identity, require
from ..vendor.examples import EXAMPLES, TENSOR


def wrap(model):
    import torch

    class CausalLogits(torch.nn.Module):
        def __init__(self, model):
            super().__init__()
            self.inner = model

        def forward(self, ids):
            return self.inner(input_ids=ids, use_cache=False).logits

    return CausalLogits(model)


def example(name=TENSOR, *, seed=13):
    import torch

    require(name in EXAMPLES and EXAMPLES[name].load, "Select a tensor example")
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        return EXAMPLES[name].load(wrap).eval()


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


class ExampleFactory:
    def __init__(self, name, seed):
        self.name = name
        self.seed = seed

    def recurrence(self, options):
        from .reference import Reference

        return Reference(**options)

    def recurrent(self, module, initial, options):
        from .stateful import StatefulStep

        options.pop("cache", None)
        return StatefulStep(
            module, initial, name=self.name, revision=f"recurrent-v1-{self.seed}", vocabulary=64, **options
        )

    def logits(self, options):
        return _target(
            example(self.name, seed=self.seed),
            name=self.name,
            revision=f"example-v1-{self.seed}",
            vocabulary=64,
            **options,
        )


def tiny(name=TENSOR, *, device="cpu", seed=13, capacity=None, context=None, **options):
    require(name in EXAMPLES, "Unknown example")
    member = EXAMPLES[name]
    if member.cpu_only:
        require(device == "cpu" and not options.get("capture"), "Use the host implementation")
        options.pop("capture", None)
    else:
        options["device"] = device
        require(context is None or context <= 256, "Example context exceeds model limit")
    require(member.cache or options.get("cache", "prefix") == "prefix", "Example uses prefix state")
    options["capacity"] = member.capacity if capacity is None else capacity
    options["context"] = member.context if context is None else context
    return member.bind(ExampleFactory(name, seed), options)
