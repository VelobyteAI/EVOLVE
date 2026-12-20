"""Dependency-free, exact integer reference steps for execution and testing."""

from dataclasses import dataclass

from ..library.data import integer, require
from ..runtime.contract import Contract, Outcome, State
from . import draft


@dataclass(frozen=True, slots=True, eq=False)
class Memory:
    tokens: tuple
    hidden: int
    proposals: tuple
    auxiliary: object = None


class Reference:
    """A small recurrent language model over 256 byte symbols.

    Transfer serializes only committed tokens. Both recurrent and predictive
    state are reconstructed by the callable on the destination.
    """

    device = "cpu"

    def __init__(self, *, drafter="none", width=4, order=0, capacity=16, context=4096):
        self.contract = Contract(
            "byte-recurrence",
            "affine-v1",
            256,
            context,
            capacity,
            (
                State("history", "bytes"),
                State("hidden", "u8", transfer="reconstruct"),
                State("proposals", "bytes", transfer="reconstruct"),
                State("workspace", "bytes", lifetime="invocation", transfer="local"),
            ),
            max_transfer_bytes=context,
            transfer_format="committed-bytes.v1",
            reusable=True,
        )
        self.drafter = drafter
        self.predictor = draft.select(drafter, self.contract, order)
        self.contract = draft.declare(self.contract, self.predictor)
        self.width = integer(width, minimum=0, maximum=256)
        self.live = set()
        self.proposed = 0
        self.accepted = 0

    def installation(self):
        return dict(
            provider="byte-recurrence.v1",
            drafter=draft.installation(self.drafter, self.predictor),
            width=self.width,
        )

    @staticmethod
    def fold(hidden, tokens):
        for x in tokens:
            hidden = (33 * hidden + x + 17) % 256
        return hidden

    def _retain(self, tokens, hidden, previous=None):
        guesses, memory = draft.predict(
            self.predictor,
            tokens,
            min(self.width, self.contract.context - len(tokens)),
            self.contract,
            previous,
        )
        state = Memory(tokens, hidden, guesses, memory)
        self.live.add(state)
        return state

    def _apply(self, row):
        state = row.state
        if state is None:
            require(row.ticket.offset == 0 and row.prompt, "Missing initial prompt")
            tokens, hidden = (), 0
        else:
            require(state in self.live and len(state.tokens) == row.ticket.offset, "Invalid state binding")
            tokens, hidden = state.tokens, state.hidden
        if row.prompt:
            state = self._retain(tokens + row.prompt, self.fold(hidden, row.prompt), row.state)
            return Outcome(row.ticket, state)

        # Verify one block. Discard the suffix after a mismatch. A wrong first
        # prediction still commits one target token and makes progress.
        proposals = state.proposals[: row.grant - 1]
        self.proposed += len(proposals)
        outputs = []
        for i in range(len(proposals) + 1):
            token = (hidden * 17 + 11) % 256
            outputs.append(token)
            hidden = self.fold(hidden, (token,))
            if token in row.stop or i == len(proposals) or proposals[i] != token:
                break
            self.accepted += 1
        state = self._retain(tokens + tuple(outputs), hidden, row.state)
        return Outcome(row.ticket, state, tuple(outputs))

    async def step(self, rows):
        require(0 < len(rows) <= self.contract.capacity, "Invalid batch extent")
        results = []
        try:
            for row in rows:
                results.append(self._apply(row))
            return tuple(results)
        except BaseException:
            for outcome in results:
                self.release(outcome.state)
            raise

    def release(self, state):
        self.live.remove(state)

    async def export(self, state):
        require(state in self.live, "Unknown state")
        return bytes(state.tokens)

    async def restore(self, payload, offset):
        require(0 < offset == len(payload) <= self.contract.context, "Invalid state extent")
        tokens = tuple(payload)
        return self._retain(tokens, self.fold(0, tokens))
