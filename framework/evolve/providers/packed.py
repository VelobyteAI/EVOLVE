from ..library.data import require
from .batched import BatchedStep


class PackedStep(BatchedStep):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.packed_batches = 0
        self.packed_rows = 0

    def _combine(self, states, past):
        import torch
        from torch.nn.functional import pad

        if not past:
            return None
        buffers = []
        for state in states:
            if state is None:
                tensor = torch.zeros(
                    (self.shape[0], self.shape[1], past, self.shape[2]),
                    device=self.device,
                    dtype=self.dtype,
                )
            elif extra := past - len(state.tokens):
                tensor = pad(state.tensors, (0, 0, extra, 0))
            else:
                tensor = state.tensors
            buffers.append(tensor)
        batch = torch.stack(buffers, dim=1) if len(states) > 1 else buffers[0].unsqueeze(1)
        return self._cache(batch.unbind())

    def _resume(self, state):
        return self._cache(state.tensors.unsqueeze(1).unbind())

    def _results(self, tensors, past, width, starts, inputs, tokens):
        import torch

        self.packed_batches += 1
        self.packed_rows += len(starts)
        values = torch.stack(tensors)
        for index, (old, row, token) in enumerate(zip(starts, inputs, tokens, strict=True)):
            selected = values[:, index]
            added = len(row)
            if added == width or not old:
                view = selected[:, :, past + width - old - added :, :]
                block = (
                    view.clone(memory_format=torch.contiguous_format)
                    if len(starts) > 1 or old + added != past + width
                    else view
                )
            else:
                block = torch.cat((selected[:, :, past - old : past, :], selected[:, :, -added:, :]), dim=2)
            yield token, block

    def _retain(self, cache, length):
        import torch

        if not isinstance(cache, torch.Tensor):
            cache = torch.cat(super()._retain(cache, length), dim=0)
        require(
            cache.shape == (self.shape[0], self.shape[1], length, self.shape[2])
            and cache.dtype == self.dtype,
            "Unexpected packed KV extent",
        )
        return cache

    def installation(self):
        return {**super().installation(), "provider": "packed-batch.v1"}
