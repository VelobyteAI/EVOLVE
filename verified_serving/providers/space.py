"""Expose a provider's controls through the ordinary library interface."""

from collections.abc import Callable
from dataclasses import dataclass

from ..library import Basis, Catalog, Domain, Primitive
from ..library.data import identity, integer, require, symbol


@dataclass(frozen=True, slots=True)
class Program:
    """Bind a trusted construction to a versioned set of operator-supplied controls.

    Any callable provider can declare a domain. Callers use the usual search,
    matching, constraint and selection machinery, including user refinements.
    The serving runtime receives only the resulting callable.
    """

    name: str
    revision: str
    domain: Domain
    construct: Callable
    witnesses: dict | None = None

    def catalog(self):
        name = symbol(self.name)
        declaration = self.domain.describe()
        basis = Basis({name: Primitive("bind", self.domain, version=self.revision)})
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
        plan = catalog.search().compose(["bind"], [choice])
        op, point = plan.calls[0]
        require(op == self.name, "Wrong model realization")
        return self.construct(**point)


BUILTINS = ("reference", "tiny-llama", "tiny-scan", "tiny-state")


def installed():
    """List operator-installed program factories without importing their modules."""
    from importlib import metadata

    entries = metadata.entry_points(group="verified_serving.programs")
    result = {}
    for entry in entries:
        key = symbol(entry.name)
        require(key not in result and key not in BUILTINS, "Ambiguous program factory")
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
    draft_source=None,
    draft_revision=None,
    draft_device="cpu",
):
    """Describe controls before constructing any model or importing Torch."""
    from .draft import discover

    name = source if source in BUILTINS else "transformers"
    target = {device_name(s): s for s in devices}
    require(target and len(target) == len(devices), "Expected distinct devices")
    require(name not in BUILTINS or revision is None, "The bundled models have fixed revisions")
    require(name != "reference" or (not capture and not draft_source), "The reference is a pure CPU model")
    require(draft_source or (draft_revision is None and draft_device == "cpu"), "Supply a draft model")
    if context is not None:
        integer(context, minimum=2, maximum=2**24)
    draft = sorted(discover())
    if draft_source:
        require("model" not in draft, "Reserved predictor name is in use")
        draft.append("model")
    options = dict(
        drafter=dict(choices=draft, default="none"),
        width=dict(min=0, max=256, default=0),
        order=dict(min=0, max=32, default=0),
        capacity=dict(min=1, max=65536, default=16 if name == "reference" else 8),
    )
    if name != "reference":
        options["device"] = dict(choices=list(target), default=next(iter(target)))
    if name in ("tiny-llama", "transformers"):
        options["cache"] = dict(choices=["prefix", "copy", "reconstruct", "uncached"], default="prefix")
    constraints = [["eq", ["eq", "$drafter", "none"], ["eq", "$width", 0]]]
    constraints.append(["eq", ["eq", "$drafter", "ngram"], ["lt", 0, "$order"]])
    domain = Domain.read(options, constraints)

    def builder(**kw):
        if context is not None:
            kw["context"] = context
        if name == "reference":
            from .reference import Reference

            return Reference(**kw)
        from .models import from_transformers, tiny

        if draft_source and kw["drafter"] == "model":
            from .neural import proposer

            kw["drafter"] = proposer(
                draft_source, device=draft_device, revision=draft_revision, offline=offline
            )
        kw["device"] = target[kw["device"]]
        if name == "transformers":
            return from_transformers(source, revision=revision, offline=offline, capture=capture, **kw)
        return tiny(name, seed=seed, capture=capture, **kw)

    active = dict(drafter="repeat", width=1)
    witnesses = dict(
        drafter=[active, dict(active, drafter="suffix")],
        width=[active, dict(active, width=2)],
        order=[dict(drafter="ngram", width=4, order=n) for n in (2, 3)],
    )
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
