"""A stateful PyTorch step with explicit, operator-supplied per-request tensor fields."""

import struct
from dataclasses import asdict, dataclass

from ..library.data import require
from ..runtime.contract import Outcome
from . import device as devices
from . import draft, transitions
from .tensor import TensorStep


@dataclass(frozen=True, slots=True, eq=False)
class Memory:
    tokens: tuple
    next_token: int
    proposals: tuple
    auxiliary: object
    fields: dict


class StatefulStep(TensorStep):
    """One transition per token. Stack fresh copies of all borrowed fields.

    A module receives a token vector and a dictionary of tensors with a
    leading row dimension. It returns [rows, vocabulary] and a dictionary
    with the same shapes and dtypes. The transfer policy replays committed
    tokens only. The operator warrants deterministic reconstruction.
    """

    def __init__(
        self,
        model,
        initial,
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
        self.initial = transitions.snapshot(initial, self.device)
        self.contract, self.layout, self.capture = transitions.describe(
            self.module,
            self.initial,
            self.device,
            name=name,
            revision=revision,
            vocabulary=vocabulary,
            context=context,
            capacity=capacity,
            capture=capture,
        )
        self._configure(revision, drafter, width, order)
        devices.finish(self.device)

    def _advance(self, tokens, memories):
        import torch

        values = {k: torch.stack([row[k] for row in memories]) for k in self.initial}
        ids = torch.tensor(tokens, dtype=torch.long, device=self.device)
        scores, successor = transitions.validate(
            self.module(ids, values), self.layout, len(tokens), self.device, self.contract.vocabulary
        )
        self.launches += 1
        outputs = scores.argmax(-1).cpu().tolist()
        # Retaining a row must not retain or alias any other row of the batch.
        states = [{k: value[i].clone() for k, value in successor.items()} for i in range(len(tokens))]
        return outputs, states

    def _retain(self, history, next_token, fields, old=None):
        width = min(self.width, self.contract.context - len(history))
        guesses, aux = draft.predict(self.predictor, history, width, self.contract, old)
        return Memory(history, next_token, guesses, aux, fields)

    def _step(self, rows):
        import torch

        scores, states, histories, guesses = [], [], [], []
        for row in rows:
            s = row.state
            if s is None:
                require(row.prompt and not row.ticket.offset, "Invalid initial state")
            else:
                require(s in self.live and row.ticket.offset == len(s.tokens), "Invalid state binding")
            histories.append(s.tokens if s else ())
            states.append(s.fields if s else self.initial)
            scores.append(s.next_token if s else None)
            guesses.append(() if row.prompt else s.proposals[: row.grant - 1])
        emitted = [[] for _ in rows]
        active = list(range(len(rows)))
        index = 0
        with torch.inference_mode():
            while active:
                tokens, again = [], []
                for i in active:
                    row = rows[i]
                    if row.prompt:
                        token = row.prompt[index]
                        if index + 1 < len(row.prompt):
                            again.append(i)
                    else:
                        token = scores[i]
                        emitted[i].append(token)
                        if token not in row.stop and index < len(guesses[i]):
                            self.proposed += 1
                            if guesses[i][index] == token:
                                self.accepted += 1
                                again.append(i)
                    tokens.append(token)
                new_scores, new_states = self._advance(tokens, [states[i] for i in active])
                for i, score, fields in zip(active, new_scores, new_states, strict=True):
                    scores[i], states[i] = score, fields
                active = again
                index += 1

        results = []
        for i, row in enumerate(rows):
            history = histories[i] + (row.prompt or tuple(emitted[i]))
            successor = self._retain(history, scores[i], states[i], row.state)
            results.append(Outcome(row.ticket, successor, tuple(emitted[i])))
        return tuple(results)

    def _restore(self, payload, offset):
        import torch

        require(
            0 < offset <= self.contract.context and len(payload) == 4 * (offset + 1),
            "Unexpected replay extent",
        )
        encoded = struct.unpack(f"<{offset + 1}I", payload)
        self.contract.tokens(encoded)
        current = [self.initial]
        with torch.inference_mode():
            for token in encoded[1:]:
                scores, current = self._advance([token], current)
        require(scores[0] == encoded[0], "State replay changed the target decision")
        return self._retain(encoded[1:], scores[0], current[0])

    def state_layout(self):
        return {k: asdict(v) for k, v in self.layout.items()}

    def installation(self):
        return {**super().installation(), "provider": "tensor-state.v1", "layout": self.state_layout()}


def example(*, seed=13, **options):
    import torch

    class Recurrent(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = torch.nn.Embedding(64, 16)
            self.input = torch.nn.Linear(16, 16)
            self.readout = torch.nn.Linear(16, 64)

        def forward(self, ids, state):
            values = state["hidden"] * 0.5 + self.embed(ids)
            hidden = torch.tanh(self.input(values))
            position = state["position"] + 1
            return self.readout(hidden) + position[:, None] * 0.001, dict(hidden=hidden, position=position)

    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        module = Recurrent()
    initial = dict(hidden=torch.zeros(16), position=torch.zeros((), dtype=torch.long))
    return StatefulStep(
        module, initial, name="tiny-state", revision=f"recurrent-v1-{seed}", vocabulary=64, **options
    )
