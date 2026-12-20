from collections import Counter
from contextlib import ExitStack
from hashlib import sha256

import torch
from safetensors import safe_open


def leaves(expr):
    match expr:
        case ["source", name]:
            yield name
        case ["pad", _, _, child]:
            yield from leaves(child)
        case ["cat", _, entries]:
            for child in entries:
                yield from leaves(child)
        case _:
            raise ValueError("Unknown vendor placement")


def assign(model, views):
    expected = dict(model.named_parameters(remove_duplicate=False))
    if views.keys() != expected.keys():
        raise ValueError("Incomplete vendor model placement")
    for name, value in views.items():
        if value.shape != expected[name].shape:
            raise ValueError(f"Unexpected checkpoint extent for {name}")
        owner, _, leaf = name.rpartition(".")
        setattr(model.get_submodule(owner), leaf, torch.nn.Parameter(value, requires_grad=False))


def materialize(root, program):
    with ExitStack() as stack:
        sources = {}
        for path in sorted(root.glob("*.safetensors")):
            archive = stack.enter_context(safe_open(path, framework="pt", device="cpu"))
            for name in archive.keys():
                if name in sources:
                    raise ValueError(f"Duplicate checkpoint tensor {name}")
                sources[name] = archive

        counts = Counter(name for expr in program.spec.weights.values() for name in leaves(expr))
        shared = {}
        contents = {}

        def source(name):
            if name in shared:
                return shared[name]
            if name not in sources:
                raise ValueError(f"Missing checkpoint tensor {name}")
            value = sources[name].get_tensor(name)
            dtype = program.spec.weight_dtype
            expected = dtype[name] if isinstance(dtype, dict) else dtype
            if value.dtype != expected:
                raise ValueError(f"Expected {name} to have dtype {expected}, got {value.dtype}")
            data = value.reshape(-1).view(torch.uint8).numpy()
            contents[name] = (list(value.shape), str(value.dtype), sha256(memoryview(data)).hexdigest())
            placed = value.to(program.device, copy=True)
            if counts[name] > 1:
                shared[name] = placed
            return placed

        def place(expr):
            match expr:
                case ["source", name]:
                    return source(name)
                case ["cat", axis, entries]:
                    return torch.cat([place(entry) for entry in entries], dim=axis)
                case ["pad", axis, size, entry]:
                    value = place(entry)
                    shape = list(value.shape)
                    shape[axis] = size
                    if size < value.shape[axis]:
                        raise ValueError("Cannot shrink a checkpoint with padding")
                    padded = value.new_zeros(shape)
                    padded.narrow(axis, 0, value.shape[axis]).copy_(value)
                    return padded
                case _:
                    raise ValueError("Unknown vendor placement")

        program.weights = {k: place(expr) for k, expr in program.spec.weights.items()}
    for name, value in (*program.model.named_parameters(), *program.model.named_buffers()):
        if value.is_meta:
            raise ValueError(f"Missing materialized weight or buffer {name}")

    return contents
