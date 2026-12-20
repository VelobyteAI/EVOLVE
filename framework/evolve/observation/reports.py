from collections import Counter

from ..library.data import reference, require
from ..toolchains.providers.catalogue import observers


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
    catalogue = observers() if local else None
    for device in devices:
        name = str(device).partition(":")[0]
        if name not in {"cuda", "cpu", "mps", "xpu", "tpu"}:
            name = "other"
        cc, memory, units = catalogue.hardware(device) if local else ((0, 0), 0, 0)
        counts[name, cc, memory, units] += 1
    return [
        dict(kind=kind, architecture=list(cc), memory_bytes=size, units=units, count=n)
        for (kind, cc, size, units), n in sorted(counts.items())
    ]


def bindings(catalog, row):
    values = [binding(catalog, c) for c in row["choices"]]
    for child in row.get("regions", ()):
        for value in bindings(catalog, child["plan"]):
            values.append(dict(value, path=[child["index"], *value.get("path", ())]))
    return values


def measurement(result, catalog, row, program=None, *, winner=True):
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
        bindings=bindings(catalog, row),
        selected=winner and row["plan"] == result["fastest_sampled"],
        generated=result["generated"],
        work={
            name: sum(x[name] for x in row["counters"])
            for name in (
                "steps",
                "rows",
                "prompt_rows",
                "transfers",
                "encoded_bytes",
                "worker_payload_bytes",
            )
        },
    )
    if program:
        space, point = program
        record["program"] = dict(snapshot=space.id, **binding(space, point))
    return record


def evaluation(result, catalog, program=None, *, winner=True):
    for row in result["results"]:
        yield measurement(result, catalog, row, program, winner=winner)


def deployment(catalog, selection, execution, contract, hardware_info, program=None):
    report = dict(
        snapshot=reference(catalog.id),
        plan=reference(selection.id),
        execution=reference(execution),
        contract=reference(contract),
        hardware=hardware_info,
        bindings=bindings(catalog, selection.plan.describe()),
    )
    if program:
        space, point = program
        report["program"] = dict(snapshot=space.id, **binding(space, point))
    return report
