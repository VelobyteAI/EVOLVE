import os
from functools import partial
from pathlib import Path

from .capture import Counters, Perf, Rdma


def describe(device):
    if str(device).partition(":")[0] != "cpu":
        return None
    return ((0, 0), os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"), os.cpu_count() or 0)


def register(observer):
    observer.provider(
        "linux.process",
        method="direct",
        metrics=("cpu", "faults", "context_switches", "io"),
        run=Counters,
        describe_device=describe,
        supports=lambda: Path("/proc/self/io").is_file(),
    )
    observer.provider(
        "linux.perf",
        method="instrumented",
        metrics=("cycles", "instructions", "cache-misses"),
        run=Perf,
        supports=Perf.available,
    )
    observer.provider(
        "linux.io_uring",
        method="instrumented",
        metrics=("submitted", "completed"),
        run=partial(
            Perf, events="io_uring:io_uring_submit_req,io_uring:io_uring_complete", name="io_uring"
        ),
        supports=lambda: Perf.available() and Path("/sys/kernel/tracing/events/io_uring").is_dir(),
    )
    observer.provider(
        "linux.rdma", method="direct", metrics=("counters",), run=Rdma, supports=lambda: bool(Rdma.files())
    )
