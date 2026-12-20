import torch


def sinkhorn(mixes, scale, base, hc, iterations, eps):
    pre = torch.sigmoid(mixes[..., :hc] * scale[0] + base[:hc]) + eps
    post = 2 * torch.sigmoid(mixes[..., hc:2 * hc] * scale[1] + base[hc:2 * hc])
    comb = (mixes[..., 2 * hc:] * scale[2] + base[2 * hc:]).unflatten(-1, (hc, hc))
    comb = comb.softmax(-1) + eps
    comb = comb / (comb.sum(-2, keepdim=True) + eps)
    for _ in range(iterations - 1):
        comb = comb / (comb.sum(-1, keepdim=True) + eps)
        comb = comb / (comb.sum(-2, keepdim=True) + eps)
    return pre, post, comb


def collapse(x, pre):
    return torch.sum(pre.unsqueeze(-1) * x.float(), dim=2).to(x.dtype)


def expand(x, residual, post, comb):
    mixed = torch.sum(comb.unsqueeze(-1) * residual.unsqueeze(-2), dim=2)
    return (post.unsqueeze(-1) * x.unsqueeze(-2) + mixed).type_as(x)
