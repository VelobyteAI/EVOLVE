import importlib.util
import shutil

from . import external, timing


def accelerated():
    if not importlib.util.find_spec("torch"):
        return False
    import torch

    return torch.cuda.is_available() and torch.version.cuda is not None


def describe(device):
    if str(device).partition(":")[0] != "cuda" or not accelerated():
        return None
    import torch

    prop = torch.cuda.get_device_properties(device)
    return ((prop.major, prop.minor), prop.total_memory, prop.multi_processor_count)


def register(observer):
    observer.provider(
        "nvidia.nvtx",
        method="instrumented",
        metrics=("ranges",),
        supports=lambda: importlib.util.find_spec("nvtx") is not None,
        run=timing.Ranges,
        describe_device=describe,
    )
    observer.provider(
        "nvidia.globaltimer",
        method="instrumented",
        metrics=("globaltimer",),
        supports=lambda: accelerated() and importlib.util.find_spec("triton") is not None,
        run=timing.Timers,
    )
    observer.provider(
        "nvidia.nsys",
        method="instrumented",
        metrics=("kernels", "memcpy", "osrt", "ranges"),
        supports=lambda: (
            accelerated() and bool(shutil.which("nsys")) and importlib.util.find_spec("nvtx") is not None
        ),
        run=external.Systems,
        wrap=external.systems,
    )
    observer.provider(
        "nvidia.ncu",
        method="replay",
        metrics=external.METRIC_IDS,
        supports=lambda: (
            accelerated() and bool(external.compute_tool()) and importlib.util.find_spec("nvtx") is not None
        ),
        run=external.Window,
        wrap=external.compute,
        verify=external.validate_counters,
    )
