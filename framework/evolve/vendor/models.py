import tomllib

from evolve.architecture.discovery import members

MODELS = members(__file__, __package__, "*/*/modeling.py", "program")


def description(name):
    with (MODELS.directory(name) / "model.toml").open("rb") as stream:
        model = tomllib.load(stream)["model"]
    if model["model"] != name:
        raise ValueError(f"Expected the model description for {name!r}")
    return model


def checkpoint(name, folder, revision, offline):
    import re
    from pathlib import Path

    if name not in MODELS:
        raise ValueError("Unknown vendor program")
    if folder is not None:
        root = Path(folder).resolve()
        if revision or not offline or not root.is_dir():
            raise ValueError("Use an existing local checkpoint without remote options")
        return root
    if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Specify --checkpoint PATH or the exact vendor --revision")
    from huggingface_hub import snapshot_download

    return Path(
        snapshot_download(
            description(name)["checkpoint"],
            revision=revision,
            local_files_only=offline,
            allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt"],
        )
    )


def construct(name, root, device, limits, parameters):
    from .serving_adapter import contract, weights

    factory = MODELS[name]
    spec = contract.Limits(**limits)
    columns = spec.pages(parameters["page_tokens"]) * parameters["page_tokens"]
    cases = (
        contract.Case("prefill", rows=1, context=columns, tokens=spec.new_tokens),
        contract.Case("step", rows=spec.rows, context=columns),
    )
    program = factory(root, spec, cases, device, parameters)
    program.source = weights.materialize(root, program)
    return program
