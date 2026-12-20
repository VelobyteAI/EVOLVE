"""Public adapter protocol. Opaque states are owned by their provider until release."""

from dataclasses import asdict, dataclass
from typing import Protocol

from ..library.data import identity, integer, names, require, symbol


@dataclass(frozen=True, slots=True)
class State:
    name: str
    representation: str
    lifetime: str = "request"
    transfer: str = "copy"

    def __post_init__(self):
        symbol(self.name)
        symbol(self.representation)
        require(self.lifetime in ("request", "invocation", "model"), "Invalid lifetime")
        require(self.transfer in ("copy", "reconstruct", "local"), "Invalid transfer mode")
        require(self.lifetime == "request" or self.transfer == "local", "Only request state can move")


@dataclass(frozen=True, slots=True)
class Contract:
    """One immutable executable and weight version per installation.

    The prompt is committed in nonempty pieces. Generation consumes the
    committed prefix and returns a nonempty suffix within the grant, truncated
    at the first stop token. Inputs remain valid until the await completes.
    """

    model: str
    version: str
    vocabulary: int
    context: int
    capacity: int
    states: tuple[State, ...]
    max_transfer_bytes: int = 0
    observations: str = "greedy"
    abi: str = "step.v1"
    transfer_format: str | None = None
    reusable: bool = False

    def __post_init__(self):
        symbol(self.model)
        require(
            type(self.version) is str and 0 < len(self.version) <= 128, "Pin the model and weight version"
        )
        integer(self.vocabulary, minimum=2, maximum=2**31 - 1)
        integer(self.context, minimum=2, maximum=2**24)
        integer(self.capacity, minimum=1, maximum=65536)
        require(
            type(self.states) is tuple and all(isinstance(x, State) for x in self.states),
            "Supply an immutable state declaration",
        )
        names([s.name for s in self.states], limit=1024)
        integer(self.max_transfer_bytes, minimum=0, maximum=2**30)
        require(self.abi == "step.v1", "Unsupported callable ABI")
        symbol(self.observations)
        require(
            type(self.reusable) is bool and (not self.reusable or self.max_transfer_bytes > 0),
            "Reusing prompts requires copyable state",
        )
        if self.transfer_format is not None:
            require(self.max_transfer_bytes > 0, "A format needs a positive transfer budget")
            require(
                isinstance(self.transfer_format, str) and 0 < len(self.transfer_format) <= 128,
                "Invalid transfer format",
            )
        if self.max_transfer_bytes:
            require(
                all(s.lifetime != "request" or s.transfer != "local" for s in self.states),
                "Cannot transfer opaque local-only request state",
            )

    @property
    def id(self):
        return identity(asdict(self))

    @property
    def service_id(self):
        """All instances implement these observations on the same request domain."""
        return identity(
            [self.abi, self.model, self.version, self.vocabulary, self.context, self.observations]
        )

    @property
    def wire_id(self):
        """Different private states require an explicitly shared, versioned encoding."""
        if not self.max_transfer_bytes:
            return None
        if self.transfer_format is None:
            return self.id
        return identity([self.service_id, self.transfer_format, self.max_transfer_bytes])

    def tokens(self, seq):
        require(type(seq) is tuple, "Expected immutable tokens")
        for token in seq:
            integer(token, minimum=0, maximum=self.vocabulary - 1)


@dataclass(frozen=True, slots=True)
class Ticket:
    request: int
    owner: int
    epoch: int
    offset: int

    def __post_init__(self):
        for value in (self.request, self.owner, self.epoch, self.offset):
            integer(value, minimum=0, maximum=2**64 - 1)


@dataclass(frozen=True, slots=True)
class Invocation:
    ticket: Ticket
    state: object
    prompt: tuple[int, ...]
    grant: int
    stop: frozenset[int]

    def __post_init__(self):
        require(bool(self.prompt) != bool(self.grant), "Exactly one of prompt or grant is required")
        integer(self.grant, minimum=0)


@dataclass(frozen=True, slots=True)
class Outcome:
    ticket: Ticket
    state: object
    tokens: tuple[int, ...] = ()

    def check(self, spec: Contract, invocation: Invocation):
        require(self.ticket == invocation.ticket, "Response ticket mismatch")
        require(
            self.state is not None and self.state is not invocation.state,
            "Expected a fresh owned successor",
        )
        spec.tokens(self.tokens)
        if invocation.prompt:
            require(not self.tokens, "Prefill cannot emit output")
        else:
            require(0 < len(self.tokens) <= invocation.grant, "No progress or grant exceeded")
            require(invocation.stop.isdisjoint(self.tokens[:-1]), "Tokens beyond first stop")
        delta = len(invocation.prompt) + len(self.tokens)
        require(self.ticket.offset + delta <= spec.context, "Context limit exceeded")
        return delta


class Callable(Protocol):
    """A provider may fuse, distribute or overlap work behind this boundary.

    None denotes an empty initial state. Input states are borrowed, never
    mutated. Results own distinct successor handles. The await is a completion
    fence even on error. On exceptions the provider disposes partial results.
    Release consumes a handle synchronously and must be infallible.
    """

    contract: Contract
    device: str

    async def step(self, rows: tuple[Invocation, ...]) -> tuple[Outcome, ...]: ...
    def release(self, state: object) -> None: ...
    async def export(self, state: object) -> bytes: ...
    async def restore(self, payload: bytes, offset: int) -> object: ...
