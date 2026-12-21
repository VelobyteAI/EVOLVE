from ..library.data import integer, require
from .contract import Invocation, Ticket


class ServingTracker:
    def __init__(self, host, approved):
        self.host = host
        self.approved = frozenset(approved)
        self.steps = 0
        self.non_progress = 0
        self.wait_with_work = 0
        self.same_req_reads = {}
        self.last_progress = {}

    def work_limit(self, scale=16):
        h = self.host
        return max(256, scale * (len(h._requests) + len(h.providers)))

    def tick(self, limit):
        self.non_progress += 1
        require(self.non_progress <= limit, "Bounded non-progress exceeded without advancing ready work")

    def progress(self, req_id=None):
        self.non_progress = 0
        self.wait_with_work = 0
        if req_id is not None:
            self.last_progress[req_id] = self.steps

    def check_fairness(self):
        h = self.host
        bound = max(64, 8 * h.max_requests)
        for req in h._requests.values():
            if not req.closed:
                since = self.last_progress.get(req.stream.id, 0)
                require(self.steps - since <= bound, "Request fairness bound exceeded")
        if h._inbox:
            since = self.last_progress.get(h._inbox[0].stream.id, 0)
            require(self.steps - since <= bound, "Inbox arrival fairness bound exceeded")

    def record_read(self, req):
        state_key = (req.offset, req.closed)
        prev = self.same_req_reads.get(req.stream.id)
        if prev is not None and prev[0] == state_key:
            count = prev[1] + 1
            require(count <= max(32, 4 * self.host.max_requests), "Repeated reads of unchanged request state")
            self.same_req_reads[req.stream.id] = (state_key, count)
        else:
            self.same_req_reads[req.stream.id] = (state_key, 1)
        self.tick(self.work_limit(32))


def validate_batch(host, approved, worker, provider, items):
    require(
        provider.contract.service_id == host.contract.service_id
        and provider.contract.version == host.contract.version,
        "Worker contract or version changed",
    )
    require(
        0 < len(items) <= provider.contract.capacity and not getattr(provider, "closed", False),
        "Invalid batch",
    )
    staged, used_states, seen_reqs = [], [], set()
    for entry in items:
        req, state = entry["req"], entry["state"]
        prompt_count, grant = entry["prompt_count"], entry["grant"]
        require(host._requests.get(req.stream.id) is req and not req.closed, "Inactive request")
        require(req.stream.id not in seen_reqs, "Duplicate request in batch")
        seen_reqs.add(req.stream.id)
        require(
            req.stream.id not in host._stop_hits and req.generated < req.limit,
            "Terminal generation state is absorbing",
        )
        require(req.outstanding is None, "Concurrent un-committed invocation on request")
        require(prompt_count >= 0 and grant >= 0 and (prompt_count > 0) != (grant > 0), "Invalid slice")
        if state is None:
            require(req.offset == 0 and req.state is None and prompt_count > 0, "Initial step requires prompt")
        else:
            meta = host._state_owners.get(id(state))
            require(meta is not None and meta[0] == worker, "State handle owned by another worker")
            require(meta[2] == req.offset, "State offset mismatch")
            if meta[1] != req.stream.id:
                require(
                    "reusable" in approved
                    and provider.contract.reusable
                    and req.state is None
                    and len(meta) >= 4
                    and meta[3] is not None
                    and meta[2] <= len(req.prompt)
                    and req.prompt[: meta[2]] == meta[3],
                    "Cross-request state handle violation",
                )
            elif len(meta) == 3:
                require(state is req.state, "Predecessor state handle mismatch")
        if prompt_count:
            require(req.offset + prompt_count <= len(req.prompt), "Prompt slice overflow")
        if grant:
            require(req.offset >= len(req.prompt), "Prompt must be consumed before generation")
            require(req.generated + grant <= req.limit, "Generation grant overflow")
        require(req.offset + prompt_count + grant <= provider.contract.context, "Context limit exceeded")
        prompt_slice = req.prompt[req.offset : req.offset + prompt_count]
        new_epoch = req.epoch + 1 if (state is not None and req.owner != worker) else req.epoch
        ticket = Ticket(req.stream.id, worker, new_epoch, req.offset)
        staged.append((req, state, new_epoch, ticket, prompt_slice, grant))
        used_states.append(state)
    return staged, used_states


def stage_invocations(worker, staged):
    borrowed, rows = [], []
    for req, state, new_epoch, ticket, prompt_slice, grant in staged:
        borrowed.append((req, req.owner, req.epoch, req.state))
        if state is not None:
            if req.owner != worker:
                req.epoch = new_epoch
            req.state = state
        req.owner = worker
        req.outstanding = ticket
        rows.append(Invocation(ticket, state, prompt_slice, grant, req.stop))
    return borrowed, rows


def validate_finish(host, req, reason):
    require(host._requests.get(req.stream.id) is req, "Unknown request handle")
    require(reason in ("stop", "length", "cancelled", "error"), "Invalid finish reason")
    require(req.outstanding is None, "Cannot finish request with uncommitted outcome")
    if reason == "stop":
        require(
            req.stream.id in host._stop_hits and (not req.closed or req.reason == "stop"),
            "Stop reason without stop token",
        )
    elif reason == "length":
        require(
            req.generated == req.limit
            and req.stream.id not in host._stop_hits
            and (not req.closed or req.reason == "length"),
            "Length reason invalid",
        )
    elif reason == "cancelled":
        require(
            req.closed and req.reason == "cancelled" and req.stream.id not in host._stop_hits,
            "Cancelled reason for non-cancelled request",
        )
    elif reason == "error":
        require(
            req.reason == "error" or req.stream.id in host._errored or host.fault is not None,
            "Error reason without error",
        )


def validate_restore(host, provider, payload, offset):
    require(
        provider.contract.wire_id is not None and provider.contract.wire_id == host.contract.wire_id,
        "Provider does not support compatible state restore",
    )
    integer(offset, minimum=1, maximum=provider.contract.context)
    require(
        type(payload) is bytes and 0 < len(payload) <= provider.contract.max_transfer_bytes,
        "Bad transfer payload",
    )
