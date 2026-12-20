from collections.abc import Callable
from dataclasses import dataclass

from ..library import Basis, Catalog, Domain, Primitive
from ..library.data import identity, integer, require, symbol
from ..vendor.examples import EXAMPLES
from ..vendor.models import MODELS
from ..vendor.predictors import DISABLED, ORDERED, PLAIN


@dataclass(frozen=True, slots=True)
class Program:
    name: str
    revision: str
    domain: Domain
    construct: Callable
    witnesses: dict | None = None

    def catalog(self):
        name = symbol(self.name)
        declaration = self.domain.describe()
        basis = Basis({name: Primitive("bind", self.domain, version=self.revision)}, entry=("bind",))
        args = {}
        fixed = set()
        for key, param in self.domain.parameters.items():
            if len(param.values) == 1:
                fixed.add(key)
                args[key] = param.default
                del declaration["parameters"][key]
            else:
                args[key] = "$" + key
        if fixed:
            from ..library.expr import expression

            terms = {k: expression(v, self.domain.parameters) for k, v in args.items()}
            declaration["where"] = [c.substitute(terms).encode() for c in self.domain.conditions]
        declaration["witnesses"] = self.witnesses or {}
        return Catalog.empty(basis).extend(
            [
                dict(
                    kind="rewrite",
                    name=name,
                    match=["bind"],
                    plan=[dict(op=name, args=args)],
                    **declaration,
                )
            ]
        )

    def realize(self, catalog, choice):
        require(catalog.basis.id == self.catalog().basis.id, "Incompatible callable provider")
        plan = catalog.search().compose(catalog.basis.entry, [choice])
        op, point = plan.calls[0]
        require(op == self.name, "Wrong model realization")
        return self.construct(**point)


BUILTINS = tuple(EXAMPLES)


def installed():
    from importlib import metadata

    entries = metadata.entry_points(group="evolve.programs")
    result = {}
    for entry in entries:
        key = symbol(entry.name)
        require(
            key not in result and key not in BUILTINS and key not in MODELS, "Ambiguous program factory"
        )
        result[key] = entry
    return result


def external(name):
    entries = installed()
    require(name in entries, f"Unknown program factory {name!r}")
    program = entries[name].load()()
    require(isinstance(program, Program) and program.name == name, "Program identity mismatch")
    return program


def device_name(device):
    return symbol(device.replace(":", "."))


def builtin(name, *, devices=("cpu",), seed=13):
    require(name in BUILTINS, "Unknown example")
    return configured(name, devices=devices, seed=seed)


def configured(
    source,
    *,
    devices=("cpu",),
    seed=13,
    revision=None,
    context=None,
    offline=True,
    capture=False,
    memory_directory=None,
    draft_source=None,
    draft_revision=None,
    draft_device="cpu",
    checkpoint=None,
):
    from .draft import discover

    if source in MODELS:
        from .vendor import configured as vendor_program

        require(
            not capture and not draft_source and not draft_revision and draft_device == "cpu",
            "Use the controls declared by the vendor program",
        )
        return vendor_program(
            source,
            devices=devices,
            checkpoint=checkpoint,
            revision=revision,
            offline=offline,
            context=context,
            memory_directory=memory_directory,
        )
    require(checkpoint is None, "Use --checkpoint with a registered vendor model")

    member = EXAMPLES.get(source)
    host = member is not None and member.cpu_only
    name = source if member else "transformers"
    target = {device_name(s): s for s in devices}
    require(target and len(target) == len(devices), "Expected distinct devices")
    require(name not in BUILTINS or revision is None, "The bundled models have fixed revisions")
    require(
        not host or (not capture and not draft_source and "cpu" in devices), "Use the host implementation"
    )
    require(draft_source or (draft_revision is None and draft_device == "cpu"), "Supply a draft model")
    if context is not None:
        integer(context, minimum=2, maximum=2**24)
    draft = sorted(discover())
    if draft_source:
        require("model" not in draft, "Reserved predictor name is in use")
        draft.append("model")
    options = dict(
        drafter=dict(choices=draft, default=DISABLED),
        width=dict(min=0, max=256, default=0),
        order=dict(min=0, max=32, default=0),
        capacity=dict(min=1, max=65536, default=member.capacity if member else 8),
    )
    if not host:
        options["device"] = dict(choices=list(target), default=next(iter(target)))
    if member is None or member.cache:
        options["cache"] = dict(
            choices=["prefix", "copy", "reconstruct", "uncached", "batched", "packed"], default="prefix"
        )
    if member is None:
        options["attention"] = dict(choices=["eager", "sdpa"], default="eager")
    constraints = [["eq", ["eq", "$drafter", DISABLED], ["eq", "$width", 0]]]
    constraints.append(["eq", ["eq", "$drafter", ORDERED], ["lt", 0, "$order"]])
    if memory_directory is not None:
        require(not capture, "Capture the unwrapped callable before attaching backing memory")
        options["resident_states"] = dict(min=0, max=65536, default=0)
        options["spill_mib"] = dict(min=1, max=1048576, default=1024)
    targets = [v for v in target if v.split(".")[0] == "cuda"]
    ceiling = context or (member.context if member else 2**20)
    graphs = targets and "cache" in options and ceiling >= 3
    if graphs:
        options["cache"]["choices"].append("graph")
        options["graph_tokens"] = dict(min=0, max=ceiling - 1, default=0)
        options["graph_entries"] = dict(min=0, max=256, default=0)
        on = ["eq", "$cache", "graph"]
        constraints.append(["eq", on, ["lt", 0, "$graph_tokens"]])
        eligible = [["eq", "$device", d] for d in targets]
        constraints.append(["any", ["ne", "$cache", "graph"], *eligible])
    pages = bool(graphs and member is None and not capture)
    if pages:
        options["cache"]["choices"].append("paged")
        from ..vendor.kernels import choices

        modes = choices()
        options["page_backend"] = dict(choices=modes, default=modes[0])
        constraints.append(["any", ["eq", "$cache", "paged"], ["eq", "$page_backend", modes[0]]])
        options["page_tokens"] = dict(choices=[0, 16, 32, 64], default=0)
        options["page_count"] = dict(min=0, max=2**20, default=0)
        policy = ["eq", "$cache", "paged"]
        constraints.extend([["eq", policy, ["lt", 0, "$" + key]] for key in ("page_tokens", "page_count")])
        constraints.append(["any", ["ne", "$cache", "paged"], *eligible])
        for size in (16, 32, 64):
            minimum = ((context or 1) + size - 1) // size
            constraints.append(["any", ["ne", "$page_tokens", size], ["lt", minimum, "$page_count"]])
    if graphs:
        graph = ["eq", "$cache", "graph"]
        enabled = ["lt", 0, "$graph_entries"]
        bounds = ["eq", graph, enabled]
        constraints.append(["any", ["eq", "$cache", "paged"], bounds] if pages else bounds)
    domain = Domain.read(options, constraints)

    def builder(**kw):
        if graphs and kw["cache"] != "graph":
            kw.pop("graph_tokens")
            if kw["cache"] != "paged":
                kw.pop("graph_entries")
        if pages and kw["cache"] != "paged":
            kw.pop("page_backend")
            kw.pop("page_tokens")
            kw.pop("page_count")
        if memory_directory is None:
            return realize(**kw)
        from ..runtime.tier import Tier

        states = kw.pop("resident_states")
        limit = kw.pop("spill_mib")
        return Tier(realize(**kw), memory_directory, resident_states=states, spill_mib=limit)

    def realize(**kw):
        if context is not None:
            kw["context"] = context
        from .models import from_transformers, tiny

        if draft_source and kw["drafter"] == "model":
            from .neural import proposer

            kw["drafter"] = proposer(
                draft_source, device=draft_device, revision=draft_revision, offline=offline
            )
        if not host:
            kw["device"] = target[kw["device"]]
        if member is None:
            return from_transformers(source, revision=revision, offline=offline, capture=capture, **kw)
        return tiny(name, seed=seed, capture=capture, **kw)

    active = dict(drafter=PLAIN[0], width=1)
    witnesses = dict(
        drafter=[active, dict(active, drafter=PLAIN[1])],
        width=[active, dict(active, width=2)],
        order=[dict(drafter=ORDERED, width=4, order=n) for n in (2, 3)],
    )
    if graphs:
        point = dict(cache="graph", graph_entries=1, graph_tokens=1)
        if len(target) > 1:
            point["device"] = targets[0]
        witnesses.update(
            {key: [point, dict(point, **{key: 2})] for key in ("graph_tokens", "graph_entries")}
        )
    if pages:
        count = ((context or 1) + 15) // 16 + 1
        base = dict(cache="paged", page_tokens=16, page_count=count)
        if len(target) > 1:
            base["device"] = targets[0]
        if len(modes) > 1:
            witnesses["page_backend"] = [base, dict(base, page_backend=modes[1])]
        witnesses["page_count"] = [base, dict(base, page_count=count + 1)]
        witnesses["page_tokens"] = [base, dict(base, page_tokens=32)]
    version = identity(
        [
            "provider.v4",
            context,
            str(source),
            revision,
            seed,
            capture,
            target,
            str(draft_source),
            draft_revision,
            draft_device,
        ]
    )
    return Program(name, version, domain, builder, witnesses)
