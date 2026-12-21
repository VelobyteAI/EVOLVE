import tomllib
from itertools import product
from math import prod
from pathlib import Path

from ..library.data import fields, integer, require
from ..library.grid import choices
from ..library.index import Binder

PROGRAM = {
    "model": str,
    "checkpoint": Path,
    "memory_directory": Path,
    "provider": str,
    "parameters": dict,
    "tune": dict,
    "device": str,
    "capacity": int,
    "revision": str,
    "allow_download": bool,
    "context": int,
}
ENGINE = {
    "replicas": int,
    "max_requests": int,
    "private_prefix": bool,
    "workers": Path,
    "training_handoff": bool,
    "controller": Path,
    "controller_id": str,
    "programs": Path,
    "programs_id": str,
    "install": Path,
    "require_library_proof": bool,
}
SERVER = {
    "host": str,
    "port": int,
    "tokenizer": str,
    "served_name": str,
    "allow_padded_vocabulary": bool,
    "default_max_tokens": int,
    "token_env": str,
}
TRACE = dict(trace_dir=Path, trace_mib=int, extract=str, profile_token_env=str)
SEARCH = {
    "max_plans": int,
    "program_budget": int,
    "prompt": list,
    "trials": int,
    "concurrency": int,
    "limit": int,
    "token_budget": int,
    "control_socket": Path,
    "lock": list,
}


def table(raw, schema, base):
    fields(raw, (), schema)
    for name, value in raw.items():
        expected = schema[name]
        if expected is Path:
            require(type(value) is str and value, f"Expected path for {name}")
            yield name, base / value
        else:
            require(type(value) is expected, f"Invalid type for {name}")
            if expected is int:
                integer(value, minimum=1)
            if expected is str:
                require(value.strip(), f"Empty {name}")
            if name in ("model", "tokenizer") and value.startswith(("./", "../")):
                value = str((base / value).resolve())
            yield name, value


def configure(args):
    path = args.config.resolve()
    require(path.stat().st_size <= 1024 * 1024, "Deployment file exceeds 1 MiB")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    fields(
        data,
        ("version", "rewrite"),
        ("program", "engine", "server", "search", "snapshot", "library", "profiling"),
    )
    require(type(data["version"]) is int and data["version"] == 1, "Unknown deployment version")
    if "library" in data:
        selection = dict(table(data["library"], {"store": Path, "snapshot": Path}, path.parent))
        require(
            len(selection) == 1 and data.get("snapshot"),
            "Select a store or export with a pinned snapshot ID",
        )
        for field, value in selection.items():
            require(value.is_file(), "Library path does not exist")
            setattr(args, field, value)
        args.expected = data["snapshot"]
    for name, value in table(data.get("profiling", {}), TRACE, path.parent):
        if args.command != "serve" and name == "profile_token_env":
            continue
        require(
            getattr(args, name) in (None, "") or (name == "trace_mib" and args.trace_mib == 64),
            "Choose one source for each profiler setting",
        )
        setattr(args, name, value)
    program = data.get("program", {})
    engine = data.get("engine", {})
    require(
        sum(k in program for k in ("model", "provider")) + ("workers" in engine) == 1,
        "Choose one model, provider or worker file",
    )
    for key, schema in (("program", PROGRAM), ("engine", ENGINE), ("server", SERVER), ("search", SEARCH)):
        for name, value in table(data.get(key, {}), schema, path.parent):
            if key == "server" and args.command != "serve":
                continue
            setattr(args, name, value)
    require(
        all(type(lock) is str and lock.count(".") >= 1 for lock in args.lock),
        "Declare locks as position.argument",
    )
    args.recipes = data["rewrite"]
    require(type(args.recipes) is list and 1 <= len(args.recipes) <= 256, "Supply [[rewrite]] entries")
    args.config_snapshot = data.get("snapshot")
    if "tune" in program:
        args.program_budget = integer(getattr(args, "program_budget", 16), minimum=1, maximum=256)
        if args.command == "benchmark" and not args.check_config:
            args.vary = args.tune
    else:
        require("program_budget" not in data.get("search", {}), "A program budget requires program tuning")
    args.max_plans = integer(getattr(args, "max_plans", 16), minimum=1, maximum=256)
    args.control_socket = getattr(args, "control_socket", None) if args.command == "serve" else None
    require(not (args.control_socket and args.install), "A fixed installation cannot be switched")
    validate_choices(args.recipes, args.max_plans)


def validate_choices(recipes, maximum):
    require(type(recipes) is list and 1 <= len(recipes) <= 256, "Invalid component choices")
    for item in recipes:
        fields(item, ("entry",), ("parameters", "tune", "alternatives"))
        options = item.get("alternatives", [])
        require(type(options) is list and len(options) < maximum, "Invalid structural options")
        for index, candidate in enumerate([item, *options]):
            if index:
                fields(candidate, ("entry",), ("parameters", "tune"))
            require(
                type(candidate["entry"]) is str
                and type(candidate.get("parameters", {})) is dict
                and type(candidate.get("tune", {})) is dict,
                "Invalid rewrite binding",
            )


def variants(search, item, budget):
    values = []
    for variant in (item, *item.get("alternatives", ())):
        selected = search.choice(variant["entry"], variant.get("parameters", {}))
        axis = variant.get("tune")
        values.extend(choices(search, selected, axis, limit=budget) if axis else (selected,))
        require(len(values) <= budget, "Configured search exceeds max_plans")
    return values


def plans(args, catalog, context):
    require(args.config_snapshot is None or args.config_snapshot == catalog.id, "Stale deployment snapshot")
    root = points(catalog, args.recipes, args.max_plans, context, args.lock)
    groups = getattr(args, "worker_axes", {})
    if not groups:
        return root
    axes = {(): root}
    contexts = {(): context}
    for path, (options, facts) in groups.items():
        axes[path] = options
        contexts[path] = facts
    require(
        prod(len(values) for values in axes.values()) <= args.max_plans,
        "Configured search exceeds max_plans",
    )
    return tuple(
        Binder(catalog).combine(
            axes, contexts=contexts, limit=args.max_plans, budget=(2 * args.max_plans + 1) * len(axes)
        )
    )


def points(catalog, recipes, maximum, context, lock):
    search = Binder(catalog)
    axes = []
    for item in recipes:
        axes.append(variants(search, item, maximum))
        require(prod(map(len, axes)) <= maximum, "Configured search exceeds max_plans")
    result = tuple(
        search.compose(
            tuple(op for choice in point for op in catalog.family(choice.entry).pattern),
            point,
            context=context,
        )
        for point in product(*axes)
    )
    require(len({p.id for p in result}) == len(result), "Duplicate plan in deployment grid")
    locks = [(int(key.split(".", 1)[0]), key.split(".", 1)[1]) for key in lock]
    if locks:
        first = result[0].restrict(locks)
        result = tuple(p.refinement(first) for p in result)
    return result


def start_service(catalog, providers, plan, args, controller):
    from ..runtime.fleet import Fleet

    if any(catalog.family(c.entry).program is not None for c in plan.choices):
        return Fleet.host(
            catalog,
            providers,
            plan,
            max_requests=args.max_requests,
            private=args.private_prefix,
            controller=controller,
        )
    return Fleet(
        catalog,
        providers,
        plan,
        max_requests=args.max_requests,
        controller=controller,
        private=args.private_prefix,
    )


def configure_control(fleet, catalog, args):
    from ..runtime.live import Control

    Control(fleet, catalog, args.candidates, private=args.private_prefix)


def deployment_choice(fleet):
    return dict(selected=fleet.plan.id)
