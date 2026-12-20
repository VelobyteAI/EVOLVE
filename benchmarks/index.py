"""Time a cold catalogue build and warm discovery without model or hardware work."""

import argparse
import gc
import json
import os
import platform
import resource
from statistics import median
from time import perf_counter_ns

from verified_serving.library import Basis, Catalog, Domain, Primitive
from verified_serving.library.index import Binder
from verified_serving.library.native import trie
from verified_serving.library.revision import Revision

from .matcher import process


def timed(func):
    start = perf_counter_ns()
    result = func()
    return result, (perf_counter_ns() - start) / 1e6


def patterns(total, operations):
    # All patterns share an anchor. Many share a suffix too. Distinct
    # implementation bindings for the same structural pattern stay selectable.
    for i in range(total):
        op = operations[i % len(operations)]
        yield {
            "kind": "rewrite",
            "name": f"r{i}",
            "match": ["start", op],
            "plan": [{"op": "start", "args": {}}, {"op": op, "args": {"size": i + 1}}],
        }


def results(catalog, backend, signature, reps):
    search, build_ms = timed(lambda: catalog.search(native=backend))
    program = signature * 1024
    view, scan_ms = timed(lambda: Revision.build(search, program))
    changed, edit_ms = timed(lambda: view.edit(80, 1, ("other",)))
    assert changed.rows == Revision.build(search, changed.program).rows

    def first():
        return next(search.match(program, limit=1)).family.id

    def all_at_boundary():
        return [row.family.id for row in search.match(program)]

    # Compare every matching family once, never assume correct pruning.
    expected, full_ms = timed(
        lambda: sorted(k for k, v in catalog.families.items() if v.pattern == signature)
    )
    assert all_at_boundary() == expected
    assert first() == expected[0]

    def bind_known():
        binder = Binder(catalog)
        return binder.compose(signature, [binder.choice(expected[0])])

    bind_samples = [timed(bind_known)[1] * 1000 for _ in range(reps)]
    rows = dict(
        bind_known_median_us=median(bind_samples),
        index_ms=build_ms,
        reference_scan_ms=full_ms,
        matched=len(expected),
        scan_2048_ms=scan_ms,
        edit_ms=edit_ms,
    )
    for name, method in [("first", first), ("all", all_at_boundary)]:
        samples = [timed(method)[1] * 1000 for _ in range(reps)]
        rows[name + "_median_us"] = median(samples)
        rows[name + "_p95_us"] = sorted(samples)[int(len(samples) * 0.95)]
    scans = [timed(lambda: Revision.build(search, program).rows)[1] for _ in range(min(reps, 21))]
    rows["median_2048_ms"] = median(scans)
    if search.native is not None:
        search.native.close()
    return rows


def run(total, reps):
    operations = [f"effect{i}" for i in range(min(2048, total))]
    config = Domain.read(dict(size=dict(min=1, max=10**9, default=1)))
    kernel = {op: Primitive(op, config) for op in operations}
    kernel["start"] = Primitive("start", Domain.read({}))
    base = Catalog.empty(Basis(kernel))
    catalog, build = timed(lambda: base.extend(patterns(total, operations)))
    signature = ("start", operations[0])
    data = {
        "families": total,
        "signatures": len(operations),
        "admit_ms": build,
        "python": results(catalog, None, signature, reps),
    }
    if os.environ.get("VS_INDEX"):
        data["rust"] = results(catalog, trie(os.environ["VS_INDEX"]), signature, reps)
    for compiler in ("rust", "rattle"):
        name = f"VS_MATCHER_{compiler.upper()}"
        if os.environ.get(name):
            data[compiler + "_subprocess"] = results(catalog, process(os.environ[name]), signature, reps)
    data["peak_process_kib_linux"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000, 100000])
    parser.add_argument("--reps", type=int, default=101)
    args = parser.parse_args()
    print(
        json.dumps(
            {"python": platform.python_version(), "machine": platform.machine(), "repetitions": args.reps}
        ),
        flush=True,
    )
    for size in args.sizes:
        gc.collect()
        print(json.dumps(run(size, args.reps)), flush=True)
