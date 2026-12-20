from collections import Counter

from ..library.data import reference, require


def binding(catalog, point):
    require(point["snapshot"] == catalog.id, "Different control snapshot")
    family = catalog.family(point["entry"])
    values = family.domain.bind(point["parameters"])
    return dict(
        entry=family.id,
        positions=[
            param.values.index(values[name]) for name, param in sorted(family.domain.parameters.items())
        ],
    )


def hardware(devices, *, local=True):
    counts = Counter()
    for device in devices:
        name = str(device).partition(":")[0]
        if name not in {"cuda", "cpu", "mps", "xpu", "tpu"}:
            name = "other"
        cc, memory, units = (0, 0), 0, 0
        if name == "cuda" and local:
            import torch

            if torch.cuda.is_available():
                prop = torch.cuda.get_device_properties(device)
                cc, memory, units = (prop.major, prop.minor), prop.total_memory, prop.multi_processor_count
        counts[name, cc, memory, units] += 1
    return [
        dict(kind=kind, architecture=list(cc), memory_bytes=size, units=units, count=n)
        for (kind, cc, size, units), n in sorted(counts.items())
    ]


def measurement(result, catalog, program=None):
    row = next(r for r in result["results"] if r["plan"] == result["fastest_sampled"])
    baseline = next(r for r in result["results"] if r["plan"] == result["baseline"])
    record = dict(
        baseline=reference(baseline["plan"]),
        baseline_median_ns=baseline["median_ns"],
        min_ns=min(row["samples_ns"]),
        max_ns=max(row["samples_ns"]),
        snapshot=reference(result["snapshot"]),
        plan=reference(row["plan"]),
        execution=reference(result["execution"]),
        contract=reference(result["contract"]),
        hardware=hardware(result["targets"], local=program is not None),
        concurrency=result["concurrency"],
        input_length=result["prompt_length"],
        output_limit=result["tokens"],
        trials=result["trials"],
        median_ns=row["median_ns"],
        warm=result["warm_identical_prompt"],
        alternatives=len(result["results"]),
        bindings=[binding(catalog, c) for c in row["choices"]],
    )
    if program:
        space, point = program
        record["program"] = dict(snapshot=space.id, **binding(space, point))
    return record
