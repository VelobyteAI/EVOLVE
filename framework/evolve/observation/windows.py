from collections import Counter
from time import monotonic_ns
from uuid import uuid4

FIELDS = (
    "activations",
    "requests",
    "prompt_tokens",
    "stop",
    "length",
    "cancelled",
    "error",
    "generated_tokens",
    "duration_ns",
    "first_token_ns",
    "first_token_count",
)


class Windows:
    def __init__(self, start=None):
        self.previous = {}
        self.at = monotonic_ns() if start is None else start

    def collect(self, stats, now=None):
        now = monotonic_ns() if now is None else now
        elapsed = max(1, now - self.at)
        self.at = now
        reports = []
        for key, counts in stats.items():
            old = self.previous.get(key, Counter())
            delta = {k: counts.get(k, 0) - old.get(k, 0) for k in FIELDS}
            self.previous[key] = Counter(counts)
            if any(delta.values()) or counts.get("in_flight", 0):
                reports.append(
                    (
                        key,
                        dict(
                            window=uuid4().hex,
                            elapsed_ns=elapsed,
                            in_flight=counts.get("in_flight", 0),
                            counters=delta,
                        ),
                    )
                )
        return reports


class Outcomes:
    def __init__(self, initial, plans):
        self.stats = {key: Counter() for key in plans}
        self.activated(initial)

    def activated(self, key):
        self.stats[key]["activations"] += 1

    def begin(self, item):
        item.started_ns = item.started_ns or monotonic_ns()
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
