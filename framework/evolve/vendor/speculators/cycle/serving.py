import torch


def factory(history, context, width, parameters):
    offsets = torch.arange(width, device=history.device)
    suffix = context.clamp(min=1, max=width)
    positions = context[:, None] - suffix[:, None] + offsets % suffix[:, None]
    return history.gather(1, positions.long()), torch.full_like(context, width)
