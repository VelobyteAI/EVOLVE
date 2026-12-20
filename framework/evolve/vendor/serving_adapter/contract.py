from dataclasses import dataclass, field
from math import prod

import torch

ROW_INPUTS = {
    "slot": torch.int32,
    "context": torch.int32,
    "continued": torch.int32,
    "new_tokens": torch.int32,
    "token_start": torch.int32,
    "final": torch.int32,
    "draft_len": torch.int32,
}


CONTEXT_STATE = "context"
NEXT_STATE = "last"
KINDS = ("inactive", "decode", "prefill")
KIND_INACTIVE = KINDS.index("inactive")
KIND_DECODE = KINDS.index("decode")
KIND_PREFILL = KINDS.index("prefill")
OUTPUTS = ("committed", "num_committed", "advance")
SCHEDULED = ("kind", "prefill_row", "tokens", "block_table", "drafts")
REQUEST = ("id", "prompt", "cached", "max_tokens", "ignore_eos", "chunk", "stops")
EVENT = ("kind", "slot", "id", "count", "context", "reason", "held", "needed")
EVENTS = ("tokens", "done", "starved")
DONE = ("stop", "length", "cancelled", "failed", "stalled")
COUNTERS = ("submitted", "admitted", "written")
SERVE_STATE = ("serve_active", "serve_id", "serve_prefilled", "serve_generated", "serve_starved_at")
NO_TOKEN = -1


@dataclass(frozen=True)
class Paged:
    name: str
    layers: int
    page_tokens: int
    heads: int
    head_dim: int
    dtype: torch.dtype

    def shape(self, pages):
        return (pages, self.heads, self.page_tokens, 2 * self.head_dim)


@dataclass(frozen=True)
class PerRequest:
    name: str
    shape: tuple
    dtype: torch.dtype


@dataclass(frozen=True)
class Input:
    name: str
    dtype: torch.dtype
    shape: tuple = ()
    default: object = 0

    def bytes(self):
        return prod(self.shape) * torch.empty((), dtype=self.dtype).element_size()


@dataclass(frozen=True)
class PagedState:
    name: str
    shape: tuple
    dtype: torch.dtype

    def allocation(self, pages, page_tokens):
        return (pages, page_tokens, *self.shape)


@dataclass(frozen=True)
class Limits:
    rows: int
    slots: int
    model_len: int
    draft: int
    new_tokens: int

    def pages(self, page_tokens):
        return -(-self.model_len // page_tokens)

    def fits(self, engine):
        return all(getattr(self, name) <= getattr(engine, name) for name in self.__dataclass_fields__)


@dataclass(frozen=True, order=True)
class Case:
    entry: str
    rows: int = 0
    context: int = 0
    tokens: int = 0
    draft: int = 0


@dataclass(frozen=True)
class Spec:
    paged: Paged
    requests: tuple
    limits: Limits
    cases: tuple = field(default=())
    paged_state: tuple = field(default=())
    weights: dict = field(default_factory=dict)
    weight_dtype: torch.dtype = torch.bfloat16
    inputs: tuple = field(default=())
    traces: tuple = field(default=())

    def __post_init__(self):
        if CONTEXT_STATE not in {state.name for state in self.requests}:
            raise ValueError(f"A program must keep the per-request {CONTEXT_STATE!r} state")
        taken = set(ROW_INPUTS) | set(SCHEDULED) | set(OUTPUTS) | set(Queues.NAMES)
        names = [declared.name for declared in self.inputs]
        clash = sorted(taken.intersection(names)) or sorted({name for name in names if names.count(name) > 1})
        if clash:
            raise ValueError(f"Model inputs {clash} repeat a name, or one the serving engine schedules with")
        trace_names = [declared.name for declared in self.traces]
        trace_clash = sorted((taken | set(names)).intersection(trace_names)) or sorted(
            {name for name in trace_names if trace_names.count(name) > 1})
        if trace_clash:
            raise ValueError(f"Trace outputs {trace_clash} repeat a name, or one the serving engine schedules with")

    def layout(self):
        paged = self.paged
        out = dict(paged=[paged.name, paged.layers, paged.page_tokens, paged.heads, paged.head_dim,
                          str(paged.dtype)],
                   requests=[[state.name, list(state.shape), str(state.dtype)] for state in self.requests],
                   paged_state=[[state.name, list(state.shape), str(state.dtype)] for state in self.paged_state],
                   inputs=[[declared.name, list(declared.shape), str(declared.dtype), declared.default]
                           for declared in self.inputs],
                   model_len=self.limits.model_len, draft=self.limits.draft)
        if self.traces:
            out["traces"] = [[declared.name, list(declared.shape), str(declared.dtype)] for declared in self.traces]
        return out


@dataclass(frozen=True)
class Serving:
    cases: tuple
    plan: object
    deliver: object

    def variants(self, device):
        for parts in ((True, False), (False, True), (True, True)):
            active = tuple(case for case, use in zip(self.cases, parts, strict=True) if use)
            yield parts, active, torch.tensor(parts, dtype=torch.int32, device=device)


@dataclass(frozen=True)
class Queues:
    stop_tokens: int
    eos: int = NO_TOKEN
    NAMES = ("requests", "prompts", "submit", "pages", "granted", "cancel", "progress", "events", "counters",
             "serve_eos", "serve_rotation", *SERVE_STATE)

    def layout(self, spec):
        request = {name: index for index, name in enumerate(REQUEST)}
        words, inputs = len(REQUEST) - 1 + self.stop_tokens, []
        for declared in spec.inputs:
            inputs.append((words, declared.bytes()))
            words += -(-declared.bytes() // 4)
        width = spec.limits.draft + 1
        return dict(request=request, stop_tokens=self.stop_tokens, request_words=words, inputs=inputs,
                    event={name: index for index, name in enumerate(EVENT)}, event_words=len(EVENT) + width,
                    capacity=2 * spec.limits.slots, events=list(EVENTS), done=list(DONE),
                    counter={name: index for index, name in enumerate(COUNTERS)})

    def buffers(self, spec, device):
        layout, limits = self.layout(spec), spec.limits
        slots, zeros = limits.slots, lambda *shape: torch.zeros(shape, dtype=torch.int32, device=device)
        out = dict(requests=zeros(slots, layout["request_words"]), prompts=zeros(slots, limits.model_len),
                   submit=zeros(slots), pages=zeros(slots, limits.pages(spec.paged.page_tokens)), granted=zeros(slots),
                   cancel=zeros(slots), progress=zeros(slots), events=zeros(layout["capacity"], layout["event_words"]),
                   counters=zeros(len(COUNTERS)), serve_rotation=zeros(1),
                   serve_eos=torch.full((1,), self.eos, dtype=torch.int32, device=device))
        out.update({name: zeros(slots) for name in SERVE_STATE})
        return out


def stop_tokens(spec, request_words):
    return request_words - (len(REQUEST) - 1) - sum(-(-declared.bytes() // 4) for declared in spec.inputs)


def cases(table):
    expanded = []
    for entry, axes in table.items():
        grid = [dict()]
        for axis, values in axes.items():
            grid = [dict(point, **{axis: value}) for point in grid for value in values]
        expanded += [Case(entry, **point) for point in grid]
    return expanded


def coverage(cases, limits):
    def covered(entry, **needed):
        return any(case.entry == entry and all(getattr(case, axis) >= value for axis, value in needed.items())
                   for case in cases)
    gaps = []
    if not covered("step", rows=limits.rows, context=limits.model_len):
        gaps.append(f"no step case covers {limits.rows} rows at context {limits.model_len}")
    if not covered("prefill", tokens=min(limits.new_tokens, limits.model_len), context=limits.model_len):
        gaps.append(f"no prefill case covers {min(limits.new_tokens, limits.model_len)} tokens at context "
                    f"{limits.model_len}")
    if any(case.entry == "serve" for case in cases) and not covered(
            "serve", rows=limits.rows, context=limits.model_len, tokens=min(limits.new_tokens, limits.model_len)):
        gaps.append(f"no serve case covers {limits.rows} rows at context {limits.model_len}")
    for draft in sorted({case.draft for case in cases if case.entry == "verify"}):
        if draft > limits.draft or not any(case.entry == "verify" and case.draft == draft and case.rows >= limits.rows
                                           and case.context >= limits.model_len for case in cases):
            gaps.append(f"verify cases of {draft} drafts do not cover {limits.rows} rows at context "
                        f"{limits.model_len} within {limits.draft} drafts")
    return gaps


def input_buffers(limits, page_tokens, device, inputs=(), traces=()):
    rows = limits.rows
    buffers = {name: torch.zeros(rows, dtype=dtype, device=device) for name, dtype in ROW_INPUTS.items()}
    for declared in inputs:
        default = torch.tensor(declared.default, dtype=declared.dtype).reshape(-1)
        buffers[declared.name] = default.expand(prod(declared.shape)).reshape(declared.shape).repeat(
            rows, *[1] * len(declared.shape)).to(device)
    buffers["kind"] = torch.zeros(rows, dtype=torch.int32, device=device)
    buffers["prefill_row"] = torch.zeros(1, dtype=torch.int32, device=device)
    buffers["tokens"] = torch.zeros(limits.new_tokens, dtype=torch.int32, device=device)
    buffers["block_table"] = torch.zeros(rows, limits.pages(page_tokens), dtype=torch.int32, device=device)
    buffers["drafts"] = torch.zeros(rows, max(limits.draft, 1), dtype=torch.int32, device=device)
    buffers["committed"] = torch.zeros(rows, limits.draft + 1, dtype=torch.int32, device=device)
    buffers["num_committed"] = torch.zeros(rows, dtype=torch.int32, device=device)
    buffers["advance"] = torch.zeros(rows, dtype=torch.int32, device=device)
    if traces:
        capacity = max(limits.new_tokens, rows * (limits.draft + 1))
        for declared in traces:
            buffers[declared.name] = torch.zeros((capacity, *declared.shape), dtype=declared.dtype, device=device)
    return buffers
