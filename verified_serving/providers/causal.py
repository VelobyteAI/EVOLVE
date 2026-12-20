"""Transformers target with one original prefill followed by singleton decode calls.

Floating-point decisions can depend on call shape. Group tokens into one
serving outcome only after verifying each target transition in serial order.
No proposal ever supplies target state. The replay strategy retains no KV.
"""

import struct
from dataclasses import dataclass, replace

from ..library.data import require
from ..runtime.contract import Outcome, State
from .draft import predict
from .tensor import TensorStep


@dataclass(frozen=True, slots=True, eq=False)
class Committed:
    tokens: tuple
    next_token: int
    prompt_length: int
    proposals: tuple
    auxiliary: object
    tensors: tuple


class CausalStep(TensorStep):
    """A Transformers model with an opaque, appendable past_key_values object."""

    def __init__(self, *args, **kwargs):
        import torch

        super().__init__(*args, **kwargs)
        self.contract = replace(
            self.contract,
            observations="greedy.cached-serial.v2",
            states=(*self.contract.states, State("prompt-length", "u32")),
            transfer_format="greedy-serial-le32.v2",
            max_transfer_bytes=8 + 4 * self.contract.context,
        )
        self.rejected_slots = 0
        with torch.inference_mode():
            _, cache = self._target((0, 1, 2), None)
            self._target((1,), cache)

    def _target(self, ids, cache):
        import torch

        inputs = torch.tensor([ids], device=self.device, dtype=torch.long)
        self.launches += 1
        output = self.module.inner(input_ids=inputs, past_key_values=cache, use_cache=True)
        require(
            output.past_key_values is not None, "Missing serial cache. Select an uncached source contract."
        )
        require(
            tuple(output.logits.shape) == (1, len(ids), self.contract.vocabulary),
            "Unexpected logits extent",
        )
        return int(output.logits[0, -1].argmax().item()), output.past_key_values

    def _replay(self, tokens, prompt_length, expected):
        token, cache = self._target(tokens[:prompt_length], None)
        for item in tokens[prompt_length:]:
            token, cache = self._target((item,), cache)
        require(token == expected, "Serial replay divergence")
        return cache

    def _resume(self, state):
        return self._replay(state.tokens, state.prompt_length, state.next_token)

    def _retain(self, cache, length):
        return ()

    def _make(self, tokens, token, prompt_length, cache, previous=None):
        proposals, memory = predict(
            self.predictor,
            tokens,
            min(self.width, self.contract.context - len(tokens)),
            self.contract,
            previous,
        )
        return Committed(tokens, token, prompt_length, proposals, memory, self._retain(cache, len(tokens)))

    def _apply(self, row):
        old = row.state
        if old is None:
            require(row.prompt and not row.ticket.offset, "Missing initial state")
            history = ()
        else:
            require(old in self.live and len(old.tokens) == row.ticket.offset, "Invalid state binding")
            history = old.tokens

        if row.prompt:
            # Sliced or partially reused prompts must end at the same prefill
            # as a single whole-prompt call, including its rounding behavior.
            require(old is None or len(history) == old.prompt_length, "Cannot extend a generated prefix")
            tokens = history + row.prompt
            token, cache = self._target(tokens, None)
            return Outcome(row.ticket, self._make(tokens, token, len(tokens), cache, old))

        cache = self._resume(old)
        next_token = old.next_token
        predicted = old.proposals[: row.grant - 1]
        emitted = []
        for i in range(len(predicted) + 1):
            actual = next_token
            emitted.append(actual)
            next_token, cache = self._target((actual,), cache)
            if actual in row.stop or i == len(predicted) or predicted[i] != actual:
                break
        committed = tuple(emitted)
        self.proposed += len(predicted)
        self.accepted += len(committed) - 1
        self.rejected_slots += len(predicted) - (len(committed) - 1)
        state = self._make(history + committed, next_token, old.prompt_length, cache, old)
        return Outcome(row.ticket, state, committed)

    def _step(self, rows):
        import torch

        with torch.inference_mode():
            return tuple(self._apply(row) for row in rows)

    def _export(self, state):
        return struct.pack(
            f"<{len(state.tokens) + 2}I", state.next_token, state.prompt_length, *state.tokens
        )

    def _recover(self, payload, history, prompt_length, token):
        require(not payload, "Unexpected trailing cache data")
        return self._replay(history, prompt_length, token)

    def _restore(self, payload, offset):
        import torch

        header = 4 * (offset + 2)
        require(
            0 < offset <= self.contract.context and len(payload) >= header, "Invalid serial state length"
        )
        token, length, *tokens = struct.unpack_from(f"<{offset + 2}I", payload)
        self.contract.tokens((token, *tokens))
        require(0 < length <= offset, "Invalid original prompt length")
        history = tuple(tokens)
        with torch.inference_mode():
            cache = self._recover(memoryview(payload)[header:], history, length, token)
            return self._make(history, token, length, cache)

    def installation(self):
        return {**super().installation(), "provider": "serial-replay.v2"}
