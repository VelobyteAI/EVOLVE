from . import Example


def load(wrap):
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


def bind(factory, options):
    return factory.logits(options)


program = Example(bind, load, cache=True, default_tensor=True)
