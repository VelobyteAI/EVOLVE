"""Content-addressed installation, separate from discovery in a newer catalog."""

import io
import json
import platform
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from ..library import PIPELINE, Invalid
from ..library.data import canonical, digest, identity, reference, require
from ..library.index import Binder
from ..library.store import read_stream, write_atomic
from . import projection
from .fleet import Fleet, capabilities


@lru_cache(maxsize=1)
def framework_id():
    root = Path(__file__).resolve().parents[1]
    sources = {
        p.relative_to(root).as_posix(): digest(p.read_bytes())
        for glob in ("*.py", "*.lean")
        for p in root.rglob(glob)
    }
    return identity(dict(sources=sources, machine=platform.machine(), python=sys.version))


def _bindings(providers):
    bindings = []
    for p in providers:
        describe = getattr(p, "installation", None)
        require(callable(describe), "Provider does not support pinning")
        bindings.append(dict(contract=p.contract.id, target=p.device, executable=describe()))
    return bindings


def execution_id(providers, *, controller=None, private=False):
    """Bind a measured selection to its exact runtime, model and target settings."""
    return identity(
        dict(
            framework=framework_id(),
            providers=_bindings(providers),
            controller=controller.id if controller else None,
            private=private,
        )
    )


def _blob(root, key):
    return Path(root) / "objects" / reference(key)[7:]


def _put(root, data):
    key = digest(data)
    path = _blob(root, key)
    if path.exists():
        require(path.read_bytes() == data, "Corrupt installation object")
    else:
        write_atomic(path, data)
    return key


def _get(root, key):
    path = _blob(root, key)
    require(path.is_file() and not path.is_symlink(), f"Installation object unavailable: {key}")
    data = path.read_bytes()
    require(digest(data) == key, f"Installation integrity check failed: {key}")
    return data


def _record_proof(root, catalog):
    from ..formal.check import check

    with tempfile.TemporaryDirectory() as d:
        folder = Path(d) / "proof"
        verified = check(catalog, output=folder)
        for name, expected in verified["files"].items():
            require(
                _put(root, (folder / name).read_bytes()) == expected, "Proof changed before installation"
            )
    return _put(root, canonical(verified))


def _require_proof(root, key, catalog):
    # Authority comes from the trusted pin supplied by the operator. These
    # checks protect a stored receipt against corruption or an incomplete copy.
    from ..formal.check import KERNEL, OPTIONS

    verified = json.loads(_get(root, key))
    require(
        verified["snapshot"] == catalog.id and verified["basis"] == catalog.basis.id,
        "Proof issued for another snapshot",
    )
    require(
        verified["options"] == list(OPTIONS)
        and identity([catalog.basis.id, verified["checked"]]) == catalog.id,
        "Wrong proof scope",
    )
    require(
        {*KERNEL, "Bindings.lean"} <= verified["files"].keys(),
        "Incomplete proof receipt",
    )
    for blob in verified["files"].values():
        _get(root, blob)


def pin(
    root,
    catalog,
    plan,
    providers,
    *,
    controller=None,
    prove=False,
    private=False,
    frontend=None,
    max_requests=256,
):
    """Install the bound call sequence and the full source snapshot required to replay it."""
    require(type(private) is bool, "Specify the prefix reuse permission")
    checked = Fleet(
        catalog, providers, plan, max_requests=max_requests, controller=controller, private=private
    ).plan
    require(plan is not None and checked.id == plan.id, "Incorrect binding")
    bindings = _bindings(providers)
    evidence = _record_proof(root, catalog) if prove else None
    payload, positions = projection.freeze(catalog, checked)
    library = _put(root, payload)
    artifact = _put(root, canonical(checked.describe()))
    return _put(
        root,
        canonical(
            dict(
                format=3,
                max_requests=max_requests,
                private=private,
                library_proof=evidence,
                frontend=frontend,
                runtime=framework_id(),
                controller=controller.id if controller else None,
                snapshot=catalog.id,
                library=library,
                positions=positions,
                artifact=artifact,
                providers=bindings,
            )
        ),
    )


def inspect_pin(root, key):
    return json.loads(_get(root, key))


def describe(root, key, *, full=False):
    """Check retained bytes for inspection. No model, plugin or controller is started."""
    manifest = inspect_pin(root, key)
    require(manifest.get("format") == 3, "Unknown installation format")
    stored = json.loads(_get(root, manifest["artifact"]))
    require(stored["snapshot"] == manifest["snapshot"], "Plan belongs to a different release")
    view = projection.activate(_get(root, manifest["library"]), manifest["snapshot"], manifest["positions"])
    proof = manifest["library_proof"]
    if proof:
        _require_proof(root, proof, view)
    workers = [
        dict(contract=p["contract"], target=p["target"], executable=identity(p["executable"]))
        for p in manifest["providers"]
    ]
    return dict(
        installation=key,
        plan=manifest["artifact"],
        binding=stored,
        providers=manifest["providers"] if full else workers,
        runtime=manifest["runtime"],
        runtime_matches=manifest["runtime"] == framework_id(),
        private_prefix=manifest["private"],
        max_requests=manifest["max_requests"],
        controller=manifest["controller"],
        frontend=manifest["frontend"],
        library_proof=proof,
        validated="local record digests only",
    )


def load(
    root,
    key,
    providers,
    *,
    controller=None,
    require_proof=False,
    private=False,
    frontend=None,
    max_requests=256,
    execution_only=False,
):
    """No default substitution or artifact reconstruction when a prerequisite is absent."""
    receipt = inspect_pin(root, key)
    require(
        receipt.get("format") == 3 and receipt["runtime"] == framework_id(),
        "Different runtime or pin format",
    )
    require(private is receipt["private"], "Private prefix permission changed")
    require(type(max_requests) is int and max_requests == receipt["max_requests"], "Request limit changed")
    require(
        canonical(receipt["providers"]) == canonical(_bindings(providers)),
        "Provider, model, placement or toolchain changed",
    )
    require(receipt["controller"] == (controller.id if controller else None), "Controller changed")
    require(frontend == receipt["frontend"], "Text frontend changed")
    blob = _get(root, receipt["artifact"])
    payload = _get(root, receipt["library"])
    if execution_only:
        catalog = projection.activate(payload, receipt["snapshot"], receipt["positions"])
    else:
        catalog = read_stream(io.BytesIO(payload), expected=receipt["snapshot"])
    proof = receipt["library_proof"]
    require(not require_proof or proof is not None, "Installation has no verified library receipt")
    if proof:
        _require_proof(root, proof, catalog)
    stored = json.loads(blob)
    search = Binder(catalog)
    choices = [search.choice(item["entry"], item["parameters"]) for item in stored["choices"]]
    plan = search.compose(PIPELINE, choices, context=capabilities(providers, private=private))
    plan = plan.restrict(stored["locks"])
    require(canonical(plan.describe()) == blob, "Pinned executable binding disagrees with the library")
    require(
        projection.closure(catalog.selection if execution_only else catalog, plan)
        == receipt["positions"].keys(),
        "Wrong activation dependency set",
    )
    return catalog, plan


def reopen(root, key, providers, *, require_proof=False, **options):
    catalog, plan = load(
        root,
        key,
        providers,
        controller=options.get("controller"),
        private=options.get("private", False),
        max_requests=options.get("max_requests", 256),
        require_proof=require_proof,
        execution_only=True,
    )
    return Fleet(catalog, providers, plan, **options)


def refine(catalog, historical, *, context=()):
    """Start a fresh search at the equivalent point. Never mutate the installation."""
    search = Binder(catalog)
    choices = [search.choice(s.entry, s.parameters) for s in historical.choices]
    current = search.compose(historical.program, choices, context=context)
    if current.calls != historical.calls:
        raise Invalid("Specialization lost the historical executable controls")
    return current.refinement(historical)
