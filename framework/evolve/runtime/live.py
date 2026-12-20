from collections import Counter
from dataclasses import dataclass
from time import monotonic_ns
from uuid import uuid4

from ..library.data import fields, frozen, integer, reference, require
from ..library.index import Plan
from .capacity import Ledger
from .layout import bind
from .programs import authorize


@dataclass(frozen=True, slots=True)
class Selection:
    plan: Plan
    id: str
    policy: str
    mode: str
    chunk: int
    codec: str | None
    quantum: int
    regions: object

    @classmethod
    def from_plan(cls, plan):
        (_, route), (_, prefill), (_, transfer), (_, decode) = plan.calls
        return cls(
            plan,
            plan.id,
            route["policy"],
            prefill["mode"],
            prefill["tokens"],
            transfer.get("codec"),
            decode["quantum"],
            frozen({i: cls.from_plan(p) for i, p in plan.regions}),
        )


class Control:
    def __init__(self, fleet, catalog, plans, *, private=False):
        require(fleet.control is None and not fleet._requests, "Enable control before admission")
        require(0 < len(plans) <= 256, "Expected an operator-defined plan set")
        require(catalog.id == fleet.plan.snapshot, "Incorrect catalogue revision")
        require(private == fleet.private, "Different isolation policy")
        self.fleet = fleet
        self.contract = fleet.contract.service_id
        self.session = uuid4().hex
        self.epoch = 0
        self.busy = False
        providers = [w.provider for w in fleet.instances]
        self.authorized = {}
        initial = fleet.plan
        for candidate in plans:
            checked = bind(catalog, providers, candidate, private=private).refinement(initial)
            require(checked.id == candidate.id, "Invalid plan or lock mismatch")
            require(
                self.storage(checked) == self.storage(initial),
                "Live switching cannot change prefix storage",
            )
            authorize(fleet.programs, checked, catalog)
            view = Selection.from_plan(checked)
            require(view.id not in self.authorized, "Duplicate plan")
            self.authorized[view.id] = view
        require(fleet.current.id in self.authorized, "Starting plan is outside the deployment")
        self.stats = {key: Counter() for key in self.authorized}
        fleet.ledger = Ledger(providers, tuple(self.authorized.values()))
        fleet.control = self

    @staticmethod
    def storage(plan):
        return {
            k: v
            for k, v in plan.calls[1][1].items()
            if k not in ("tokens", "mode") and not k.startswith("@")
        }

    @property
    def revision(self):
        return f"{self.session}.{self.epoch}"

    def activate(self, target, expected):
        require(expected == self.revision, "Deployment changed. Read status again.")
        require(reference(target) in self.authorized, "Plan outside operator-approved set")
        require(self.fleet.ready, "Deployment unavailable")
        require(self.fleet.contract.service_id == self.contract, "Callable changed. Reload the deployment.")
        selected = self.authorized[target]
        require(self.fleet.supports(selected), "Insufficient live capacity")
        if self.fleet.current.id != target:
            self.fleet.current = selected
            self.epoch += 1
        return self.status()

    def begin(self, item):
        item.started_ns = monotonic_ns()
        stats = self.stats[item.assignment.id]
        stats["requests"] += 1
        stats["prompt_tokens"] += len(item.prompt)
        stats["in_flight"] += 1

    def finish(self, item):
        stats = self.stats[item.assignment.id]
        stats["in_flight"] -= 1
        stats[item.reason] += 1
        stats["generated_tokens"] += item.generated
        stats["duration_ns"] += monotonic_ns() - item.started_ns
        if item.first_ns:
            stats["first_token_ns"] += item.first_ns - item.started_ns
            stats["first_token_count"] += 1

    def status(self):
        return dict(
            revision=self.revision,
            plan=self.fleet.current.id,
            snapshot=self.fleet.plan.snapshot,
            contract=self.contract,
            plans=len(self.authorized),
            training=self.fleet.training.phase if self.fleet.training else None,
            released_bytes={str(k): v.observed for k, v in self.fleet.training.releases.items()}
            if self.fleet.training and self.fleet.training.phase == "sleeping"
            else {},
            ready=self.fleet.ready and self.fleet.contract.service_id == self.contract,
        )

    async def dispatch(self, message):
        op = message.get("action")
        if op not in ("sleep", "wake"):
            return self.handle(message)
        fields(
            message, ("action", "expected", "minimum_bytes") if op == "sleep" else ("action", "expected")
        )
        service = self.fleet.training
        require(service is not None, "Training handoff is disabled")
        require(self.revision == message["expected"], "Deployment changed. Read status again.")
        require(not self.busy, "A training handoff is already in progress")
        if op == "sleep":
            minimum = integer(message["minimum_bytes"], minimum=1)
            require(self.fleet.ready, "Serving is already paused")
        else:
            require(service.phase == "sleeping" and service.mode == "offload", "No offloaded deployment")
        self.busy = True
        self.epoch += 1
        try:
            if op == "sleep":
                await service.sleep(minimum)
            else:
                await service.reserve_weights()
                await service.wake()
            return self.status()
        finally:
            self.busy = False

    def handle(self, message):
        op = message.get("action")
        if op == "activate":
            fields(message, ("action", "plan", "expected"))
            return self.activate(message["plan"], message["expected"])
        if op == "plans":
            fields(message, ("action",), ("offset", "limit"))
            offset = integer(message.get("offset", 0), minimum=0, maximum=len(self.authorized))
            limit = integer(message.get("limit", 16), minimum=1, maximum=32)
            selected = list(self.authorized.items())[offset : offset + limit]
            return dict(**self.status(), candidates=[dict(id=k, **s.plan.describe()) for k, s in selected])
        fields(message, ("action",))
        if op == "stats":
            return dict(
                **self.status(),
                counters={k: dict(v) for k, v in self.stats.items()},
                workers=[
                    dict(
                        index=w.index,
                        device=w.provider.device,
                        load=w.load,
                        queued=len(w.queue),
                        available=w.available,
                        steps=w.steps,
                        rows=w.rows,
                        prompt_rows=w.prompt_rows,
                        free_units=list(self.fleet.ledger.left[w.index]),
                        counters={
                            key: getattr(w.provider, key)
                            for key in (
                                "captures",
                                "replays",
                                "replay_rows",
                                "launches",
                                "input_tokens",
                                "forward_rows",
                                "packed_batches",
                                "packed_rows",
                                "attention_layers",
                                "cache_writes",
                                "paged_rows",
                                "page_high_water",
                                "pages_held",
                                "proposed",
                                "accepted",
                                "rejected_slots",
                            )
                            if type(getattr(w.provider, key, None)) is int
                        },
                    )
                    for w in self.fleet.instances
                ],
                metrics=dict(self.fleet.metrics),
            )
        require(op == "status", "Unknown control action")
        return self.status()
