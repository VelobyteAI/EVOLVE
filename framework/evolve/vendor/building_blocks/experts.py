import torch
import torch.nn.functional as F
from torch import nn

from .layers import Linear


class Expert(nn.Module):

    def __init__(self, dim, inner, kind, limit, block=None):
        super().__init__()
        self.limit = limit
        self.w1, self.w3 = Linear(dim, inner, kind, block=block), Linear(dim, inner, kind, block=block)
        self.w2 = Linear(inner, dim, kind, block=block)

    def forward(self, x, weights=None):
        gate, up = self.w1(x).float(), self.w3(x).float()
        if self.limit > 0:
            up, gate = up.clamp(-self.limit, self.limit), gate.clamp(max=self.limit)
        x = F.silu(gate) * up if weights is None else weights * (F.silu(gate) * up)
        return self.w2(x.to(torch.bfloat16))


class MoE(nn.Module):

    def __init__(self, gate, experts, shared_experts):
        super().__init__()
        self.gate, self.experts, self.shared_experts = gate, nn.ModuleList(experts), shared_experts

    def forward(self, x):
        shape = x.shape
        x = x.flatten(0, -2)
        weights, indices = self.gate(x)
        y = torch.zeros_like(x, dtype=torch.float32)
        for number, expert in enumerate(self.experts):
            hit = indices == number
            routed = hit.any(-1, keepdim=True)
            out = expert(x, (weights * hit).sum(-1, keepdim=True))
            y = y + torch.where(routed, out.float(), 0.0)
        return (y + self.shared_experts(x)).type_as(x).view(shape)
