"""Device, library and numeric policy bindings recorded outside the serving loop."""


def resolve(device):
    import torch

    device = torch.device(device)
    if device.type == "cuda" and device.index is None:
        device = torch.device("cuda", torch.cuda.current_device())
    return str(device)


def binding(device, module):
    import torch

    details = dict(
        torch=str(torch.__version__),
        device=device,
        precision=torch.get_float32_matmul_precision(),
        deterministic=torch.are_deterministic_algorithms_enabled(),
        threads=torch.get_num_threads(),
        module=type(module).__qualname__,
    )
    if type(getattr(module, "inner", None)).__module__.startswith("transformers."):
        import transformers

        details.update(
            transformers=transformers.__version__, implementation=type(module.inner).__qualname__
        )
    if device.startswith("cuda"):
        props = torch.cuda.get_device_properties(device)
        details.update(
            cuda=torch.version.cuda,
            name=props.name,
            capability=[props.major, props.minor],
            memory=props.total_memory,
            cudnn=torch.backends.cudnn.version(),
        )
    elif device == "cpu":
        details.update(cpu=torch.backends.cpu.get_cpu_capability())
    return details


def finish(device):
    """Eager adapters use the current stream. Other launch policies owe their own fence."""
    import torch

    target = torch.device(device)
    if target.type == "cpu":
        return
    api = getattr(torch, target.type, None)
    if hasattr(api, "current_stream"):
        api.current_stream(target).synchronize()
    elif hasattr(api, "synchronize"):
        api.synchronize()
    else:
        raise ValueError("Device needs an explicit completion adapter")
