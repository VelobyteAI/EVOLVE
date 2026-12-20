"""Compress only exact runs of literal argument vectors in a novelty comparison."""

from . import emit


def runs(points):
    """Partition ordered vectors into progressions. Include every distinct point."""
    points = sorted(set(points))
    start = 0
    while start < len(points):
        first = points[start]
        stop = start + 1
        step = (0,) * len(first)
        if stop < len(points):
            step = tuple(y - x for x, y in zip(first, points[stop], strict=True))
            stop += 1
            while stop < len(points) and all(
                y - x == delta for x, y, delta in zip(points[stop - 1], points[stop], step, strict=True)
            ):
                stop += 1
        yield first, step, stop - start
        start = stop


def separate(key, target, points):
    """Lean checks every integer index, including both endpoints and all internal points."""
    for group, (first, step, count) in enumerate(runs(points)):
        premise = ["0 ≤ i", f"i < {count}"]
        for base, delta, wanted in zip(first, step, target, strict=True):
            premise.append(f"({base} + i * ({delta}) = {wanted})")
        yield emit._goal(f"run_{key[7:]}_{group}", {"index": "i"}, premise, "False")
