from ..library.data import digest, integer, require
from .serving_checks import (
    ServingTracker,
    stage_invocations,
    validate_batch,
    validate_finish,
    validate_restore,
)


class ServingCapabilities:
    def __init__(self, host, *, approved=frozenset()):
        self.host = host
        self.approved = frozenset(approved)
        self.tracker = ServingTracker(host, self.approved)

    def handlers(self):
        return {
            "poll": self.poll,
            "wait": self.wait,
            "worker_count": lambda: len(self.host.providers),
            "worker_ready": self.worker_ready,
            "worker_capacity": self.worker_capacity,
            "worker_context": self.worker_context,
            "req_info": self.req_info,
            "step_batch": self.step_batch,
            "export_state": self.export_state,
            "restore_state": self.restore_state,
            "release_state": self.release_state,
            "commit": self.commit,
            "finish": self.finish,
        }

    def scoped_handlers(self, basis):
        all_handlers = self.handlers()
        return {
            name: fn
            for name, fn in all_handlers.items()
            if (prim := basis.primitives.get(name)) is not None
            and prim.capability is not None
            and prim.needs <= self.approved
        }

    def poll(self, limit):
        h = self.host
        require(h.fault is None, "ServingHost faulted")
        integer(limit, minimum=0, maximum=4096)
        taken = []
        while h._inbox and len(taken) < limit:
            item = h._inbox.popleft()
            self.tracker.last_progress.setdefault(item.stream.id, self.tracker.steps)
            taken.append(item)
        if taken:
            self.tracker.progress()
        else:
            self.tracker.tick(self.tracker.work_limit(8))
        return taken

    async def wait(self):
        h = self.host
        while True:
            if h.fault is not None:
                return False
            has_inbox = bool(h._inbox)
            has_cancelled = any(r.closed for r in h._requests.values())
            has_active = any(not r.closed for r in h._requests.values())
            worker_up = any(not getattr(p, "closed", False) for p in h.providers)
            if not has_inbox and not has_cancelled and has_active and worker_up:
                require(False, "Cannot wait while ready work is pending")
            if has_inbox or has_cancelled:
                self.tracker.wait_with_work += 1
                require(
                    self.tracker.wait_with_work <= 1,
                    "Waiting with ready work cannot establish progress",
                )
                return True
            if h.closed or h.paused:
                return False
            h._wakeup.clear()
            if h._inbox or h.closed or h.paused or h.fault is not None or any(
                r.closed for r in h._requests.values()
            ):
                continue
            await h._wakeup.wait()
            self.tracker.progress()

    def worker(self, worker):
        integer(worker, minimum=0, maximum=len(self.host.providers) - 1)
        return self.host.providers[worker], self.host.ownerships[worker], self.host.locks[worker]

    def worker_ready(self, worker):
        p, _, _ = self.worker(worker)
        self.tracker.tick(self.tracker.work_limit(16))
        return not getattr(p, "closed", False)

    def worker_capacity(self, worker):
        return self.worker(worker)[0].contract.capacity

    def worker_context(self, worker):
        return self.worker(worker)[0].contract.context

    def req_info(self, req):
        require(self.host._requests.get(req.stream.id) is req, "Unknown request handle")
        self.tracker.record_read(req)
        return dict(
            id=req.stream.id,
            prompt_len=len(req.prompt),
            limit=req.limit,
            offset=req.offset,
            generated=req.generated,
            cancelled=req.closed,
        )

    def _release_handles(self, states):
        h = self.host
        for st in states:
            if st is not None:
                meta = h._state_owners.pop(id(st), None)
                if meta is not None and id(st) in h.ownerships[meta[0]].held:
                    h.ownerships[meta[0]].release(st)

    async def step_batch(self, worker, items):
        h = self.host
        require(h.fault is None, "ServingHost faulted")
        provider, ownership, lock = self.worker(worker)
        all_states = [entry["state"] for entry in items if entry["state"] is not None]
        borrowed = []
        try:
            staged, used_states = validate_batch(h, self.approved, worker, provider, items)
            borrowed, rows = stage_invocations(worker, staged)
            async with lock:
                results = await provider.step(tuple(rows))
                deltas = ownership.accept(tuple(rows), results)
        except BaseException:
            for req, old_owner, old_epoch, old_state in borrowed:
                req.outstanding = None
                req.owner = old_owner
                req.epoch = old_epoch
                req.state = old_state
                h._errored.add(req.stream.id)
                h._tainted_reqs.add(req.stream.id)
            self._release_handles(all_states)
            raise
        self.tracker.steps += 1
        self.tracker.progress()
        h.metrics["steps"] += 1
        h.metrics["rows"] += len(rows)
        h.metrics["prompt_rows"] += sum(bool(r.prompt) for r in rows)
        out = []
        for entry, old_state, result, delta in zip(items, used_states, results, deltas, strict=True):
            req = entry["req"]
            if old_state is not None:
                h._state_owners.pop(id(old_state), None)
                ownership.release(old_state)
            if not req.current(result.ticket):
                ownership.release(result.state)
                req.outstanding = None
                out.append(
                    dict(req=req, ok=False, delta=0, tokens_count=0, hit_stop=False, hit_limit=False, state=None, outcome=None)
                )
                continue
            h._state_owners[id(result.state)] = (worker, req.stream.id, req.offset + delta)
            self.tracker.last_progress[req.stream.id] = self.tracker.steps
            hit_stop = bool(result.tokens and result.tokens[-1] in req.stop)
            generated = max(0, req.offset + delta - len(req.prompt))
            out.append(
                dict(
                    req=req,
                    ok=True,
                    delta=delta,
                    tokens_count=len(result.tokens),
                    hit_stop=hit_stop,
                    hit_limit=generated == req.limit,
                    state=result.state,
                    outcome=(req, result, delta),
                )
            )
        self.tracker.check_fairness()
        return out

    async def export_state(self, worker, state):
        h = self.host
        require("portable" in self.approved and h.fault is None, "Portable export not approved")
        provider, _, lock = self.worker(worker)
        require(
            provider.contract.wire_id is not None and provider.contract.wire_id == h.contract.wire_id,
            "Provider does not support compatible state export",
        )
        meta = h._state_owners.get(id(state))
        require(meta is not None and meta[0] == worker, "State handle owned by another worker")
        require(meta[1] not in h._tainted_reqs and meta[1] not in h._errored, "Cannot export tainted state")
        req_obj = h._requests.get(meta[1])
        require(req_obj is not None and not req_obj.closed and meta[2] > 0, "Cannot export closed or empty state")
        async with lock:
            payload = await provider.export(state)
        require(type(payload) is bytes and 0 < len(payload) <= provider.contract.max_transfer_bytes, "Bad export")
        prefix = req_obj.prompt[: meta[2]] if meta[2] <= len(req_obj.prompt) else None
        h._exports[digest(payload)] = (
            meta[1],
            meta[2],
            prefix,
            provider.contract.wire_id,
            provider.contract.transfer_format,
            provider.contract.version,
        )
        self.tracker.tick(self.tracker.work_limit(16))
        return payload

    async def restore_state(self, worker, payload, offset):
        h = self.host
        require("portable" in self.approved and h.fault is None, "Portable restore not approved")
        provider, ownership, lock = self.worker(worker)
        validate_restore(h, provider, payload, offset)
        key = digest(payload)
        require(key in h._exports, "Unrecognized state export")
        source_req, expected_offset, prefix, wire_id, fmt, version = h._exports[key]
        require(source_req not in h._tainted_reqs and source_req not in h._errored, "Cannot restore tainted state")
        require(
            wire_id == provider.contract.wire_id
            and fmt == provider.contract.transfer_format
            and version == provider.contract.version,
            "Transfer format or version mismatch",
        )
        require(offset == expected_offset, "Restore offset mismatch")
        async with lock:
            state = ownership.acquire(await provider.restore(payload, offset))
        h._state_owners[id(state)] = (worker, source_req, offset, prefix)
        self.tracker.tick(self.tracker.work_limit(16))
        return state

    def release_state(self, worker, state):
        _, ownership, _ = self.worker(worker)
        meta = self.host._state_owners.pop(id(state), None)
        require(meta is not None and meta[0] == worker, "State handle owned by another worker")
        ownership.release(state)
        self.tracker.tick(self.tracker.work_limit(32))

    def commit(self, req, outcome):
        h = self.host
        target_req, result, delta = outcome
        require(h._requests.get(req.stream.id) is req and target_req is req, "Cross-request outcome commit violation")
        require(req.stream.id not in h._stop_hits and req.generated < req.limit, "Terminal generation state is absorbing")
        if not req.current(result.ticket):
            if req.closed or req.outstanding == result.ticket:
                req.outstanding = None
            self.tracker.wait_with_work = 0
            return False
        req.commit(result, delta)
        self.tracker.progress(req.stream.id)
        if result.tokens and result.tokens[-1] in req.stop:
            h._stop_hits.add(req.stream.id)
        h.metrics["committed_tokens"] += len(result.tokens)
        return True

    def finish(self, req, reason, state):
        h = self.host
        validate_finish(h, req, reason)
        if state is not None:
            meta = h._state_owners.pop(id(state), None)
            require(meta is not None and meta[1] == req.stream.id, "Unknown or foreign state handle at finish")
            h.ownerships[meta[0]].release(state)
        req.end(reason)
        h._requests.pop(req.stream.id, None)
        h._stop_hits.discard(req.stream.id)
        h._errored.discard(req.stream.id)
        self.tracker.same_req_reads.pop(req.stream.id, None)
        self.tracker.last_progress.pop(req.stream.id, None)
        if reason in ("cancelled", "error"):
            h._tainted_reqs.add(req.stream.id)
        self.tracker.progress()
        h.metrics["retired"] += 1
        req.finished.set()
