from dataclasses import replace

from ..library.data import identity, require
from ..runtime.training import Memory
from ..vendor.predictors import PREDICTORS
from .batched import BatchedStep
from .cached import CachedStep
from .causal import CausalStep
from .graphed import GraphedStep
from .intake import weight_id
from .neural import Neural
from .packed import PackedStep
from .paged import PagedStep
from .tensor import TensorStep


def _index(device):
    import torch

    dev = torch.device(device)
    require(dev.type == "cuda", "CUDA provider required")
    return dev.index if dev.index is not None else torch.cuda.current_device()


def _synchronize(providers):
    import torch

    for device in _devices(providers):
        torch.cuda.synchronize(device)


def _devices(providers):
    targets = {_index(p.device) for p in providers}
    for p in providers:
        if type(p.drafter) is Neural and p.drafter.device.startswith("cuda"):
            targets.add(_index(p.drafter.device))
    return targets


class CudaAllocator:
    def __init__(self):
        self.descriptors = {}
        self.predictors = {}

    def measure(self, providers):
        import torch

        require(
            all(
                type(p)
                in (TensorStep, CausalStep, CachedStep, BatchedStep, PackedStep, GraphedStep, PagedStep)
                and not p.live
                for p in providers
            ),
            "Expected idle eager tensor callables",
        )
        _synchronize(providers)
        result = {}
        for d in sorted(_devices(providers)):
            result[d] = Memory(
                torch.cuda.mem_get_info(d)[0], torch.cuda.memory_reserved(d), torch.cuda.memory_allocated(d)
            )
        return result

    def release(self, providers, mode):
        import torch

        self.descriptors = {}
        for p in providers:
            if type(p) is GraphedStep:
                p.graphs.clear()
            if type(p) is PagedStep:
                p.offload()
            if type(p.drafter) is Neural:
                pred = p.drafter
                require(
                    pred.device == "cpu" or pred.device.startswith("cuda"), "Unsupported predictor device"
                )
                if pred not in self.predictors:
                    self.predictors[pred] = weight_id(pred.module)
                    pred.module.cpu()
            else:
                require(
                    type(p.drafter) is str and p.drafter in PREDICTORS,
                    "An external predictor needs its own handoff",
                )
            require(
                all(t.device.index == _index(p.device) for t in p.module.parameters()),
                "Unsupported parameter placement",
            )
            self.descriptors[p] = (
                weight_id(p.module),
                [tuple(param.shape) for param in p.module.parameters()],
            )
            p.module.cpu()
            if mode == "discard":
                with torch.no_grad():
                    for param in p.module.parameters():
                        param.set_(torch.empty(0, dtype=param.dtype))
        _synchronize(providers)
        torch.cuda.empty_cache()
        _synchronize(providers)

    def reserve(self, providers, mode):
        import torch

        with torch.no_grad():
            for p in providers:
                if mode == "discard":
                    for param, shape in zip(p.module.parameters(), self.descriptors[p][1], strict=True):
                        param.set_(torch.empty(shape, dtype=param.dtype))
                p.module.to(p.device)
        _synchronize(providers)

    def install(self, providers, weights):
        import torch

        for p in providers:
            reference = p.module.state_dict()
            require(reference.keys() == weights.keys(), "Incomplete checkpoint")
            for key, tensor in weights.items():
                template = reference[key]
                require(
                    isinstance(tensor, torch.Tensor)
                    and tensor.shape == template.shape
                    and tensor.dtype == template.dtype,
                    f"Incompatible tensor {key}",
                )
            p.module.load_state_dict(weights, strict=True)
            for name, tensor in p.module.state_dict().items():
                require(torch.equal(tensor.cpu(), weights[name].cpu()), "Inconsistent tied weights")
            checksum = weight_id(p.module)
            old = p.contract
            p.contract = replace(old, version=identity([old.version, "update", checksum]))
            p.capture = None
            self.descriptors[p] = (checksum, [])
        _synchronize(providers)

    def rebind(self, providers):
        for pred, checksum in self.predictors.items():
            pred.module.to(pred.device)
            require(weight_id(pred.module) == checksum, "Predictor restoration mismatch")
        for p in providers:
            require(weight_id(p.module) == self.descriptors[p][0], "Weight restoration mismatch")
            require(not p.live, "Stale serving state")
            require(
                all(t.device.index == _index(p.device) for t in p.module.parameters()),
                "Missing device allocation",
            )
            if type(p) is PagedStep:
                p.validate_weights()
            else:
                p._score([(0,)])
        _synchronize(providers)
        self.descriptors = {}
        self.predictors = {}
