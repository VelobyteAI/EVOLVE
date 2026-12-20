"""Trusted tensor-program intake. Capture is structural evidence, never an equality proof."""

import hashlib
import json
from dataclasses import asdict, dataclass

from ..library.data import digest, identity, integer, require
from ..runtime.contract import Contract, State


@dataclass(frozen=True, slots=True)
class Capture:
    graph_id: str
    operations: tuple
    inputs: tuple
    outputs: tuple
    ranges: tuple
    example: tuple
    semantics: str = "structural-only"

    def describe(self):
        return asdict(self)


def weight_id(model):
    """Hash canonical tensor contents, shape, name and dtype outside the serving loop."""
    import torch

    h = hashlib.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        data = tensor.detach().contiguous().reshape(-1).view(torch.uint8).cpu().numpy()
        descriptor = [name, list(tensor.shape), str(tensor.dtype), data.nbytes]
        h.update(json.dumps(descriptor, separators=(",", ":")).encode())
        h.update(memoryview(data))
    return "sha256:" + h.hexdigest()


def export_model(model, ids, *, dynamic_tokens=None):
    import torch

    shapes = None
    if dynamic_tokens is not None:
        integer(dynamic_tokens, minimum=3)
        require(2 < ids.shape[1] <= dynamic_tokens, "Use at least three example tokens")
        shapes = ({1: torch.export.Dim("tokens", min=2, max=dynamic_tokens)},)
    with torch.no_grad():
        program = torch.export.export(model, (ids,), dynamic_shapes=shapes, strict=False)
    sig = program.graph_signature
    require(
        not sig.buffers_to_mutate and not sig.user_inputs_to_mutate, "Undeclared mutation in captured model"
    )
    require(len(sig.user_inputs) == 1 and len(sig.user_outputs) == 1, "Expected a single logits callable")
    operations = tuple(str(node.target) for node in program.graph.nodes if node.op == "call_function")
    ranges = tuple(sorted((str(k), str(v)) for k, v in program.range_constraints.items()))
    capture = Capture(
        digest(str(program).encode()),
        operations,
        tuple(sig.user_inputs),
        tuple(sig.user_outputs),
        ranges,
        tuple(ids.shape),
    )
    return program, capture


def infer(model, device, *, name, revision, vocabulary, context, capacity, capture=False):
    """Admit the declared greedy token interface and independently check I/O structure.

    Causality, supported lengths beyond the checked probes and numerical behavior
    remain provider obligations. A capture records only its own guards and scope.
    """
    import torch

    integer(vocabulary, minimum=2, maximum=2**31 - 1)
    integer(context, minimum=4, maximum=2**24)
    integer(capacity, minimum=1, maximum=65536)
    require(isinstance(revision, str) and revision, "Model source revision required")
    ids = torch.zeros((1, 3), device=device, dtype=torch.long)
    model.eval()
    with torch.inference_mode():
        scores = model(ids)
        require(
            isinstance(scores, torch.Tensor)
            and scores.is_floating_point()
            and tuple(scores.shape) == (1, 3, vocabulary),
            "Expected [batch,time,vocabulary] logits",
        )
    evidence = export_model(model, ids, dynamic_tokens=context)[1] if capture else None
    version = identity([revision, weight_id(model), str(scores.dtype), name])
    states = (
        State("prefix", "u32"),
        State("next", "u32"),
        State("proposals", "u32", transfer="reconstruct"),
        State("model", "tensors", lifetime="model", transfer="local"),
        State("workspace", "tensors", lifetime="invocation", transfer="local"),
    )
    return Contract(
        name,
        version,
        vocabulary,
        context,
        capacity,
        states,
        max_transfer_bytes=(context + 1) * 4,
        transfer_format="greedy-prefix-le32.v1",
        reusable=True,
    ), evidence
