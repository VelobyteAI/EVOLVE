import json
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .data import MAX_BYTES, Invalid, canonical, digest, fields, parse, reference, require


def package_bytes(value):
    data = (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
    require(len(data) <= MAX_BYTES, "Formatted contribution exceeds the package budget")
    return data


def read_package(path):
    path = Path(path)
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_BYTES,
        f"Expected a small regular file: {path}",
    )
    data = path.read_bytes()
    raw = parse(data)
    require(data == package_bytes(raw), "Expected canonical package bytes")
    key = digest(canonical(raw))
    require(path.name == key[7:] + ".json", f"Expected filename {key[7:]}.json")
    return raw


def directory(path):
    root = Path(path)
    require(root.is_dir() and not root.is_symlink(), "Invalid contribution directory")
    return [read_package(p) for p in sorted(root.iterdir())]


def dependencies(raw):
    kind = raw.get("kind")
    require(kind in ("rewrite", "specialize", "equal"), "Unknown declaration kind")
    if kind != "rewrite":
        return {reference(raw.get("left")), reference(raw.get("right"))}
    plan = raw.get("plan")
    require(isinstance(plan, list) and all(type(s) is dict for s in plan), "Invalid plan")
    dependencies = {reference(step["use"]) for step in plan if "use" in step}
    if "trial" in raw:
        trial = fields(
            raw["trial"], ("baseline", "workload", "objective", "parameters", "baseline_parameters")
        )
        dependencies.add(reference(trial["baseline"]))
    return dependencies


def ordered(batch, existing):
    data = {}
    for value in batch:
        raw = parse(value if isinstance(value, (str, bytes)) else canonical(value))
        key = digest(canonical(raw))
        require(key not in data and key not in existing, "Duplicate contribution")
        data[key] = raw
    edges = {}
    for key, raw in sorted(data.items()):
        deps = dependencies(raw)
        require(all(d in existing or d in data for d in deps), "Missing dependency")
        edges[key] = sorted(d for d in deps if d not in existing)
    try:
        for key in TopologicalSorter(edges).static_order():
            yield key, data[key]
    except CycleError as exc:
        raise Invalid("Cyclic contribution dependencies") from exc
