import argparse
import json
import resource
import tempfile
from pathlib import Path
from statistics import median

from evolve.library import Store

from .index import timed


def family(i):
    return dict(
        kind="rewrite",
        name=f"k{i}",
        match=["prefill"],
        requires=["device.cuda"] if i else ["device.cpu"],
        plan=[dict(op="ingest", args=dict(mode="direct", tokens=i + 1))],
    )


def first(matches):
    return next(iter(matches), None)


def sample(func, repeats):
    values = [timed(func)[1] * 1000 for _ in range(repeats)]
    return dict(median_us=median(values), p95_us=sorted(values)[int(repeats * 0.95)])


def run(size, repeats):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d, "catalog.sqlite")
        store = Store(root)
        after, publish_ms = timed(
            lambda: store.publish((family(i) for i in range(size)), expected=store.empty.id)
        )
        lookup = after.family("k0").id
        query = ["prefill"]
        facts = ["device.cpu", "assigned"]
        search, build_ms = timed(after.search)
        answers = [o.describe() for o in search.match(query, facts=facts)]
        assert len(answers) == 1 and answers[0]["id"] == lookup
        assert answers[0]["id"] == next(k for k, v in after.families.items() if v.needs <= set(facts))
        data = dict(rows=size, publish_ms=publish_ms, memory_index_ms=build_ms, bytes=root.stat().st_size)
        data["memory"] = sample(lambda: first(search.match(query, facts=facts)), repeats)

        def cold():
            with store.discover(after.id) as view:
                return first(view.match(query, facts=facts))

        result, data["first_open_ms"] = timed(cold)
        assert result == answers[0]
        data["reopen"] = sample(cold, repeats)
        with store.discover(after.id) as view:
            assert list(view.match(query, facts=facts)) == answers
            assert list(view.match(query, facts=[])) == []
            assert view.inspect(lookup) == after.inspect(lookup)
            data["sqlite"] = sample(lambda: first(view.match(query, facts=facts)), repeats)
            data["inspect"] = sample(lambda: view.inspect(lookup), repeats)
        data["peak_process_kib_linux"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Exercise cold local lookups and a skewed family requiring an absent guarantee."
    )
    parser.add_argument("--size", type=int, default=100000)
    parser.add_argument("--reps", type=int, default=101)
    args = parser.parse_args()
    run(args.size, args.reps)
