"""Capture a named tensor-state transition without assuming an attention cache."""

from dataclasses import asdict, dataclass

from ..library.data import identity, integer, require, symbol
from ..runtime.contract import Contract, State
from .intake import Capture, weight_id


@dataclass(frozen=True, slots=True)
class Layout:
    shape: tuple
    dtype: str
    initial: str

    @classmethod
    def read(cls, value):
        import torch

        from ..library.data import digest

        data = value.detach().contiguous().reshape(-1).view(torch.uint8).cpu().numpy()
        return cls(tuple(value.shape), str(value.dtype), digest(memoryview(data)))


def snapshot(initial, device):
    import torch

    require(type(initial) is dict and 0 < len(initial) <= 256, "Supply named initial state tensors")
    for name, tensor in initial.items():
        symbol(name)
        symbol("memory." + name)
        require(
            isinstance(tensor, torch.Tensor) and tensor.layout == torch.strided,
            "Expected a dense state tensor",
        )
    return {k: v.detach().to(device).clone() for k, v in sorted(initial.items())}


def validate(output, layout, batch, device, vocabulary):
    import torch

    require(isinstance(output, tuple) and len(output) == 2, "Return logits and a successor state")
    scores, values = output
    require(
        isinstance(scores, torch.Tensor)
        and scores.is_floating_point()
        and tuple(scores.shape) == (batch, vocabulary)
        and str(scores.device) == device,
        "Return one logits vector per input row",
    )
    require(type(values) is dict and values.keys() == layout.keys(), "State field mismatch")
    for key, spec in layout.items():
        value = values[key]
        require(
            isinstance(value, torch.Tensor)
            and tuple(value.shape) == (batch, *spec.shape)
            and str(value.dtype) == spec.dtype
            and str(value.device) == device
            and value.layout == torch.strided,
            f"State extent, dtype or device changed for {key}",
        )
    return scores, values


def _capture(module, tokens, fields):
    import torch

    from ..library.data import digest

    with torch.no_grad():
        program = torch.export.export(module, (tokens, fields), strict=False).run_decompositions({})
    signature = program.graph_signature
    require(
        not signature.buffers_to_mutate and not signature.user_inputs_to_mutate,
        "Captured transition mutates a borrowed input",
    )
    require(
        len(signature.user_inputs) == len(signature.user_outputs) == len(fields) + 1,
        "Unexpected stateful graph boundary",
    )
    return Capture(
        digest(str(program).encode()),
        tuple(str(node.target) for node in program.graph.nodes if node.op == "call_function"),
        tuple(signature.user_inputs),
        tuple(signature.user_outputs),
        tuple(sorted((str(k), str(v)) for k, v in program.range_constraints.items())),
        tuple(tokens.shape),
    )


def describe(module, initial, device, *, name, revision, vocabulary, context, capacity, capture):
    import torch

    integer(vocabulary, minimum=2, maximum=2**31 - 1)
    integer(capacity, minimum=1, maximum=65536)
    integer(context, minimum=2, maximum=2**24)
    require(isinstance(revision, str) and revision, "Supply a stable source revision")
    layout = {k: Layout.read(t) for k, t in initial.items()}
    tokens = torch.zeros(1, device=device, dtype=torch.long)
    fields = {k: t.unsqueeze(0).clone() for k, t in initial.items()}
    evidence = _capture(module, tokens, fields) if capture else None
    with torch.inference_mode():
        scores, _ = validate(module(tokens, fields), layout, 1, device, vocabulary)
    version = identity(
        [
            "tensor-state.v1",
            revision,
            weight_id(module),
            str(scores.dtype),
            {k: asdict(v) for k, v in layout.items()},
        ]
    )
    states = (
        State("prefix", "u32"),
        State("next", "u32"),
        *(State("memory." + k, field.dtype, transfer="reconstruct") for k, field in layout.items()),
        State("proposals", "u32", transfer="reconstruct"),
        State("model", "tensors", lifetime="model", transfer="local"),
        State("workspace", "tensors", lifetime="invocation", transfer="local"),
    )
    contract = Contract(
        name,
        version,
        vocabulary,
        context,
        capacity,
        states,
        max_transfer_bytes=(context + 1) * 4,
        transfer_format="tensor-state-replay-le32.v1",
        reusable=True,
    )
    return contract, layout, evidence
