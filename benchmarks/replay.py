"""Compare full authoring reload with verified activation of a single pinned plan."""

import argparse
import gc
import json
import tempfile
from statistics import median
from time import perf_counter_ns

from verified_serving.library import Catalog
from verified_serving.providers.reference import Reference
from verified_serving.runtime.fleet import default_plan
from verified_serving.runtime.installation import inspect_pin, load, pin


def extra(n):
    for i in range(n):
        yield dict(
            kind="rewrite",
            name=f"extra{i}",
            match=["prefill"],
            plan=[dict(op="ingest", args=dict(tokens=10001 + i, mode="direct"))],
        )


def measure(n, reps):
    catalog = Catalog.bundled().extend(extra(n))
    baseline = default_plan(catalog).restrict([(1, "tokens")])
    providers = [Reference()]
    with tempfile.TemporaryDirectory() as root:
        key = pin(root, catalog, baseline, providers)
        report = dict(
            records=len(catalog.objects),
            dependencies=len(inspect_pin(root, key)["positions"]),
            plan=baseline.id,
            snapshot=catalog.id,
            repetitions=reps,
        )
        del catalog
        gc.collect()
        for name, fast in [("activation", True), ("authoring", False)]:
            times = []
            for _ in range(reps if fast else 1):
                start = perf_counter_ns()
                view, current = load(root, key, providers, execution_only=fast)
                times.append((perf_counter_ns() - start) / 1e6)
                if current.describe() != baseline.describe() or view.id != baseline.snapshot:
                    raise RuntimeError("Replayed a different plan")
                del view, current
            report[name + "_ms"] = times
            report[name + "_median_ms"] = median(times)
        return report


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--extra", type=int, default=100000)
    args.add_argument("--reps", type=int, default=11)
    opts = args.parse_args()
    print(json.dumps(measure(opts.extra, opts.reps)))
