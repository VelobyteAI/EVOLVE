import torch


def factory(history, context, width, parameters):
    last = history.gather(1, (context - 1).long()[:, None])
    return last.expand(-1, width).contiguous(), torch.full_like(context, width)
