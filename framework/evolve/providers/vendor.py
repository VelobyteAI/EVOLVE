from ..library import Domain
from ..library.data import identity, integer, require
from ..vendor import models
from ..vendor.predictors import DISABLED
from ..vendor.speculators.served import compatible
from .space import Program, device_name


def declared(rule, limit):
    if rule["kind"] == "str":
        return dict(choices=rule["choices"], default=rule["default"])
    require(rule["kind"] == "int", "Unsupported vendor control")
    lo = rule["min"]
    hi = min(rule["max"], limit) if limit is not None else rule["max"]
    return dict(min=lo, max=hi, default=min(hi, rule.get("default", lo)))


def configured(name, *, devices, checkpoint, revision, offline, context, memory_directory):
    root = models.checkpoint(name, checkpoint, revision, offline)
    target = {device_name(s): s for s in devices}
    require(target and len(target) == len(devices), "Expected distinct devices")
    descriptor = models.description(name)
    rules = models.MODELS[name].parameters(root)
    max_context = min(descriptor["max_context"], rules["page_tokens"]["max"])
    length = integer(context if context is not None else max_context, minimum=2, maximum=max_context)
    limits = dict(draft=min(256, length), page_tokens=min(65536, length))
    settings = {k: declared(rule, limits.get(k)) for k, rule in rules.items() if k != "drafter"}
    settings["page_tokens"]["default"] = min(settings["page_tokens"]["max"], 16)
    options = sorted(compatible(name))
    require(DISABLED not in options, "Reserved auxiliary name")
    witnesses = {}
    conditions = []
    if options:
        settings["drafter"] = dict(choices=[DISABLED, *options], default=DISABLED)
        conditions.append(["eq", ["eq", "$drafter", DISABLED], ["eq", "$draft", 0]])
        first = dict(drafter=options[0], draft=1)
        witnesses = dict(
            draft=[first, dict(first, draft=2)], drafter=[first, dict(first, drafter=options[1])]
        )
    else:
        settings["draft"] = dict(choices=[0], default=0)
        settings["drafter"] = dict(choices=[DISABLED], default=DISABLED)
    settings["device"] = dict(choices=list(target), default=next(iter(target)))
    settings["capacity"] = dict(min=1, max=65536, default=1)
    if memory_directory is not None:
        settings["resident_states"] = dict(min=0, max=65536, default=0)
        settings["spill_mib"] = dict(min=1, max=1048576, default=1024)
    domain = Domain.read(settings, conditions)
    source = identity(["vendor.v1", descriptor, (root / "config.json").read_text()])
    key = identity([source, revision, length, target])

    def build(device, capacity, **parameters):
        from .device import resolve
        from .vendor_step import VendorStep

        resident = parameters.pop("resident_states", None)
        spill = parameters.pop("spill_mib", None)
        specification = dict(
            rows=capacity, slots=capacity, model_len=length, new_tokens=length, draft=parameters["draft"]
        )
        program = models.construct(name, root, resolve(target[device]), specification, parameters)
        result = VendorStep(name, key, source, program)
        if memory_directory is not None:
            from ..runtime.tier import Tier

            return Tier(result, memory_directory, resident_states=resident, spill_mib=spill)
        return result

    return Program(name, key, domain, build, witnesses)
