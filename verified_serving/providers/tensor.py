"""Portable fixed-prefix tensor adapter for arbitrary trusted PyTorch logits callables."""

import struct
from collections import defaultdict
from dataclasses import asdict, dataclass

from ..library.data import integer, require
from ..runtime.completion import complete
from ..runtime.contract import Outcome
from . import device as devices
from . import draft, intake


@dataclass(frozen=True, slots=True, eq=False)
class Prefix:
    tokens: tuple
    next_token: int
    proposals: tuple
    auxiliary: object = None


class TensorStep:
    """Compute the next greedy token with the target at every committed position.

    This reference realization deliberately recomputes each prefix, allowing a
    model with no exportable KV at all. It groups equal lengths to avoid padding.
    Providers with stronger prefix-stability guarantees can verify drafts in one pass.
    """

    def __init__(
        self,
        model,
        *,
        name,
        revision,
        vocabulary,
        context,
        capacity,
        device="cpu",
        drafter="none",
        width=4,
        order=0,
        capture=False,
    ):
        self.device = devices.resolve(device)
        self.module = model.to(self.device).eval()
        self.contract, self.capture = intake.infer(
            self.module,
            self.device,
            name=name,
            revision=revision,
            vocabulary=vocabulary,
            context=context,
            capacity=capacity,
            capture=capture,
        )
        self._configure(revision, drafter, width, order)

    def _configure(self, revision, drafter, width, order):
        self.revision = revision
        self.drafter = drafter
        self.width = integer(width, minimum=0, maximum=256)
        self.predictor = draft.select(drafter, self.contract, order)
        self.contract = draft.declare(self.contract, self.predictor)
        if hasattr(self.predictor, "supports"):
            self.predictor.supports(self.contract)
        self.live = set()
        self.launches = 0
        self.proposed = 0
        self.accepted = 0

    def _score(self, prefixes):
        import torch

        result = [None] * len(prefixes)
        groups = defaultdict(list)
        for i, ids in enumerate(prefixes):
            groups[len(ids)].append(i)
        with torch.inference_mode():
            for length, group in groups.items():
                ids = torch.tensor([prefixes[i] for i in group], device=self.device, dtype=torch.long)
                logits = self.module(ids)
                self.launches += 1
                require(
                    tuple(logits.shape) == (len(group), length, self.contract.vocabulary),
                    "Target returned an incompatible shape",
                )
                # Reading all selected IDs completes this invocation before release.
                tokens = logits[:, -1].argmax(-1).cpu().tolist()
                for i, value in zip(group, tokens, strict=True):
                    result[i] = value
        return result

    def _state(self, tokens, next_token, previous=None):
        width = min(self.width, self.contract.context - len(tokens))
        proposals, memory = draft.predict(self.predictor, tokens, width, self.contract, previous)
        return Prefix(tokens, next_token, proposals, memory)

    def _step(self, rows):
        prefixes, proposals, emitted, outputs = [], [], [], []
        for row in rows:
            if row.state is None:
                require(row.prompt and row.ticket.offset == 0, "Invalid initial prompt")
            else:
                require(
                    row.state in self.live and len(row.state.tokens) == row.ticket.offset, "Stale input"
                )
            prefixes.append((row.state.tokens if row.state else ()) + row.prompt)
            proposals.append(() if row.prompt else row.state.proposals[: row.grant - 1])
            emitted.append([])
            outputs.append(None)
        active = list(range(len(rows)))
        while active:
            finished = set()
            for i in active:
                if rows[i].prompt:
                    finished.add(i)
                    continue
                token = outputs[i] if emitted[i] else rows[i].state.next_token
                index = len(emitted[i])
                emitted[i].append(token)
                prefixes[i] += (token,)
                if token in rows[i].stop or index >= len(proposals[i]):
                    finished.add(i)
                else:
                    self.proposed += 1
                    if token != proposals[i][index]:
                        finished.add(i)
                    else:
                        self.accepted += 1
            scores = self._score([prefixes[i] for i in active])
            for i, score in zip(active, scores, strict=True):
                outputs[i] = score
            active = [i for i in active if i not in finished]
        return tuple(
            Outcome(row.ticket, self._state(prefixes[i], outputs[i], row.state), tuple(emitted[i]))
            for i, row in enumerate(rows)
        )

    def _fenced(self, work, *args):
        try:
            return work(*args)
        finally:
            devices.finish(self.device)
            if hasattr(self.predictor, "finish"):
                self.predictor.finish()

    async def step(self, rows):
        require(0 < len(rows) <= self.contract.capacity, "Invalid batch size")
        result = await complete(self._fenced, self._step, rows)
        self.live.update(out.state for out in result)
        return result

    def release(self, state):
        self.live.remove(state)

    async def export(self, state):
        require(state in self.live, "Stale input")
        return await complete(self._fenced, self._export, state)

    def _export(self, state):
        return struct.pack(f"<{len(state.tokens) + 1}I", state.next_token, *state.tokens)

    async def restore(self, payload, offset):
        memory = await complete(self._fenced, self._restore, payload, offset)
        self.live.add(memory)
        return memory

    def _restore(self, payload, offset):
        require(
            0 < offset <= self.contract.context and len(payload) == (offset + 1) * 4, "Unexpected extent"
        )
        raw = struct.unpack(f"<{offset + 1}I", payload)
        self.contract.tokens(raw)
        ids = raw[1:]
        score = self._score([ids])[0]
        require(score == raw[0], "Prefix replay divergence")
        return self._state(ids, score)

    def installation(self):
        proposer = draft.installation(self.drafter, self.predictor)
        return dict(
            provider="torch.v1",
            source=self.revision,
            toolchain=devices.binding(self.device, self.module),
            weight=intake.weight_id(self.module),
            drafter=proposer,
            width=self.width,
            capture=asdict(self.capture) if self.capture else None,
        )
