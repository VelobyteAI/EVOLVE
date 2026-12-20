import importlib.util

from .timing import Events


def supported():
    if not importlib.util.find_spec("torch"):
        return False
    import torch

    driver = getattr(torch, "accelerator", None)
    if not driver or not driver.is_available() or not hasattr(driver, "device_index"):
        return False
    stream = driver.current_stream()
    event = torch.Event(stream.device, enable_timing=True)
    event.record(stream)
    event.synchronize()
    return hasattr(stream, "stream_id") and event.elapsed_time(event) == 0


def describe(device):
    if str(device).partition(":")[0] == "cpu" or not importlib.util.find_spec("torch"):
        return None
    import torch

    driver = getattr(torch, "accelerator", None)
    if (
        not driver
        or not driver.is_available()
        or driver.current_accelerator().type != str(device).partition(":")[0]
    ):
        return None
    target = torch.device(device)
    _, total = driver.get_memory_info(target.index)
    return ((0, 0), total, 0)


def register(observer):
    observer.provider(
        "accelerator.timestamps",
        method="direct",
        metrics=("device_ns", "stream_gap_ns"),
        supports=supported,
        run=Events,
        describe_device=describe,
    )
