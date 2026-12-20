import inspect
from dataclasses import replace

from ..library.data import require
from ..runtime.contract import Outcome
from .cached import CachedStep


class BatchedStep(CachedStep):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, transfer="copy", **kwargs)
        signature = inspect.signature(self.module.inner.forward)
        require(
            {"input_ids", "position_ids", "attention_mask", "past_key_values", "use_cache"}
            <= signature.parameters.keys(),
            "Batching requires explicit positions, mask and cache inputs",
        )
        self.last_only = "logits_to_keep" in signature.parameters
        self.contract = replace(self.contract, observations="greedy.masked-batch.v1")
        self.forward_rows = 0
        self.input_tokens = 0

    def _combine(self, states, past):
        import torch
        from torch.nn.functional import pad

        if not past:
            return None
        if len(states) == 1:
            return self._resume(states[0])
        tensors = []
        for layer in range(self.shape[0]):
            pieces = []
            for state in states:
                if state is None:
                    x = torch.zeros(
                        (1, self.shape[1], past, self.shape[2]), dtype=self.dtype, device=self.device
                    )
                else:
                    x = state.tensors[layer]
                    missing = past - len(state.tokens)
                    if missing:
                        x = pad(x, (0, 0, missing, 0))
                pieces.append(x)
            tensors.append(torch.cat(pieces))
        return self._cache(tensors)

    def _separate(self, tensors, row, past, old, width, added):
        import torch

        for value in tensors:
            x = value[row : row + 1]
            if added == width or not old:
                end = past + width
                selected = x[:, :, end - old - added : end, :]
                yield (
                    selected.clone(memory_format=torch.contiguous_format)
                    if value.shape[0] > 1
                    else selected
                )
            else:
                yield torch.cat((x[:, :, past - old : past, :], x[:, :, -added:, :]), dim=2)

    def _batch(self, states, inputs):
        import torch

        count = len(states)
        starts = [len(s.tokens) if s else 0 for s in states]
        past, width = max(starts), max(map(len, inputs))
        require(past + width <= self.contract.context, "Batch exceeds model context")
        ids, masks, positions = [], [], []
        for start, row in zip(starts, inputs, strict=True):
            size = len(row)
            ids.append([0] * (width - size) + list(row))
            masks.append([0] * (past - start) + [1] * start + [0] * (width - size) + [1] * size)
            positions.append([0] * (width - size) + list(range(start, start + size)))
        options = dict(logits_to_keep=1) if self.last_only else {}
        cache = self._combine(states, past)
        output = self.module.inner(
            input_ids=torch.tensor(ids, device=self.device, dtype=torch.long),
            position_ids=torch.tensor(positions, device=self.device, dtype=torch.long),
            attention_mask=torch.tensor(masks, device=self.device, dtype=torch.long),
            past_key_values=cache,
            use_cache=True,
            **options,
        )
        self.launches += 1
        self.forward_rows += count
        self.input_tokens += sum(map(len, inputs))
        require(
            tuple(output.logits.shape) == (count, 1 if self.last_only else width, self.contract.vocabulary),
            "Wrong batch logits",
        )
        tokens = output.logits[:, -1].argmax(-1).cpu().tolist()
        tensors = self._tensors(output.past_key_values)
        require(
            len(tensors) == self.shape[0]
            and all(
                tuple(v.shape) == (count, self.shape[1], past + width, self.shape[2])
                and v.dtype == self.dtype
                for v in tensors
            ),
            "Wrong batched cache shape",
        )
        yield from self._results(tensors, past, width, starts, inputs, tokens)

    def _results(self, tensors, past, width, starts, inputs, tokens):
        for index, (old, row, token) in enumerate(zip(starts, inputs, tokens, strict=True)):
            parts = tuple(self._separate(tensors, index, past, old, width, len(row)))
            yield token, self._cache(parts)

    def _groups(self, active, states, inputs):
        for prompt in (False, True):
            current = []
            past = width = 0
            for i in active:
                if (len(inputs[i]) > 1) != prompt:
                    continue
                n = len(states[i].tokens) if states[i] else 0
                m = len(inputs[i])
                if current and max(past, n) + max(width, m) > self.contract.context:
                    yield current
                    current = []
                    past = width = 0
                current.append(i)
                past = max(past, n)
                width = max(width, m)
            if current:
                yield current

    def _step(self, rows):
        import torch

        active = list(range(len(rows)))
        states = [row.state for row in rows]
        emitted = [[] for _ in rows]
        guesses = []
        for row in rows:
            state = row.state
            if state is None:
                require(row.prompt and row.ticket.offset == 0, "Missing initial state")
            else:
                require(state in self.live and len(state.tokens) == row.ticket.offset, "Stale input")
                require(
                    not row.prompt or state.prompt_length == len(state.tokens),
                    "Cannot extend a generated prefix",
                )
            guesses.append(() if row.prompt else state.proposals[: row.grant - 1])
        self.proposed += sum(map(len, guesses))
        with torch.inference_mode():
            while active:
                inputs = {i: rows[i].prompt or (states[i].next_token,) for i in active}
                again = []
                for group in self._groups(active, states, inputs):
                    outputs = self._batch([states[i] for i in group], [inputs[i] for i in group])
                    for i, (token, cache) in zip(group, outputs, strict=True):
                        previous = states[i]
                        history = (previous.tokens if previous else ()) + inputs[i]
                        if not rows[i].prompt:
                            actual = inputs[i][0]
                            index = len(emitted[i])
                            emitted[i].append(actual)
                            if (
                                actual not in rows[i].stop
                                and index < len(guesses[i])
                                and guesses[i][index] == actual
                            ):
                                self.accepted += 1
                                again.append(i)
                                states[i] = replace(
                                    previous,
                                    tokens=history,
                                    next_token=token,
                                    tensors=self._retain(cache, len(history)),
                                )
                                continue
                            self.rejected_slots += len(guesses[i]) - index
                        length = len(history) if rows[i].prompt else previous.prompt_length
                        states[i] = self._make(history, token, length, cache, rows[i].state)
                active = again
        return tuple(Outcome(row.ticket, states[i], tuple(emitted[i])) for i, row in enumerate(rows))

    def installation(self):
        return {**super().installation(), "provider": "masked-batch.v1", "last_only": self.last_only}
