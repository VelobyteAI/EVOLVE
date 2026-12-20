import torch
from torch import nn
from torch.nn import functional as F

from . import quantized


def parameter(shape, dtype):
    return nn.Parameter(torch.empty(shape, dtype=dtype, device="meta"), requires_grad=False)


class Linear(nn.Module):

    def __init__(self, inputs, outputs, kind="fp8", compute=None, block=None):
        super().__init__()
        self.kind, self.compute, self.block = kind, compute, block
        if kind in ("fp8", "fp4") and block is None:
            raise ValueError(f"An {kind} Linear takes its checkpoint's quantization group")
        if kind == "fp8":
            self.weight = parameter((outputs, inputs), torch.float8_e4m3fn)
            self.scale = parameter((-(-outputs // block), -(-inputs // block)), torch.float8_e8m0fnu)
        elif kind == "fp4":
            self.weight = parameter((outputs, inputs // 2), torch.int8)
            self.scale = parameter((outputs, inputs // block), torch.float8_e8m0fnu)
        else:
            self.weight = parameter((outputs, inputs), torch.bfloat16)
            self.scale = None

    def forward(self, x):
        if self.compute is not None:
            return F.linear(x.to(self.compute), self.weight.to(self.compute))
        return quantized.linear(x, self.weight, self.scale, self.block)

    def dense(self, dtype=torch.bfloat16):
        if self.scale is None:
            return self.weight.to(dtype)
        return quantized.weight(self.weight, self.scale, self.block).to(dtype)


class RMSNorm(nn.Module):

    def __init__(self, dim, eps):
        super().__init__()
        self.eps = eps
        self.weight = parameter((dim,), torch.bfloat16)

    def forward(self, x):
        dtype = x.dtype
        x = x.float()
        x = x * torch.rsqrt(x.square().mean(-1, keepdim=True) + self.eps)
        return (self.weight * x).to(dtype)
