import json
from dataclasses import asdict
from pathlib import Path

from ..library.data import require
from ..providers.space import BUILTINS, configured, device_name, external, installed


def provider_args(parser):
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--model",
        default="reference",
        help="reference, tiny-llama, tiny-scan, tiny-state, an installed Transformers directory or a pinned Hub ID",
    )
    source.add_argument("--provider", help="explicit operator-installed program factory")
    parser.add_argument("--parameters", type=json.loads, default={}, help="JSON object of program controls")
    parser.add_argument("--revision", help="full commit for a Hugging Face repository")
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--device")
    parser.add_argument("--capacity", type=int)
    parser.add_argument("--context", type=int, help="explicit input plus output token limit")
    parser.add_argument("--drafter")
    parser.add_argument("--draft-model", help="optional greedy model behind the step")
    parser.add_argument("--draft-device", default="cpu")
    parser.add_argument("--draft-revision")
    parser.add_argument("--width", type=int)
    parser.add_argument("--cache", help="A cache setting from the controls declared by the provider")
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--memory-directory", type=Path, help="private file backing for live request state")


def add_commands(cmds):
    p = cmds.add_parser("providers", help="list trusted program entry points without importing them")
    p.set_defaults(callback=lambda *_: dict(examples=BUILTINS, installed=sorted(installed())))
    p = cmds.add_parser("controls", help="inspect an example or installed program's controls")
    p.add_argument("model")
    p.add_argument("--memory-directory", type=Path)
    p.set_defaults(callback=controls)
    p = cmds.add_parser("contract", help="inspect a bound step, including private state lifetimes")
    provider_args(p)
    p.add_argument("--rattle-out", type=Path, help="write the generated Rattle boundary to a new file")
    p.add_argument(
        "--formal", action="store_true", help="verify the registered parameter space with Rattle and Lean"
    )
    p.set_defaults(callback=contract)


def controls(args, catalog):
    source = (
        external(args.model)
        if args.model in installed()
        else configured(args.model, devices=("cpu", "cuda"), memory_directory=args.memory_directory)
    )
    return source.catalog().inspect(source.name)


def selection(args):
    require(type(args.parameters) is dict, "Supply a JSON object for --parameters")
    params = args.parameters.copy()
    if args.provider:
        require(
            not any(
                (args.revision, args.allow_download, args.draft_model, args.draft_revision, args.capture)
            )
            and args.draft_device == "cpu"
            and args.context is None
            and args.memory_directory is None,
            "Use the installed program's own declared controls",
        )
        source = external(args.provider)
    else:
        device = args.device or "cpu"
        if args.model == "reference":
            require(device == "cpu", "The reference program is a CPU callable")
        source = configured(
            args.model,
            devices=(device,),
            revision=args.revision,
            context=args.context,
            memory_directory=args.memory_directory,
            offline=not args.allow_download,
            capture=args.capture,
            draft_source=args.draft_model,
            draft_revision=args.draft_revision,
            draft_device=args.draft_device,
        )
    for key in ("capacity", "drafter", "width", "cache", "device"):
        value = getattr(args, key)
        if value is None:
            continue
        if key == "device" and not args.provider:
            if args.model == "reference":
                continue
            value = device_name(value)
        if (
            key == "cache"
            and value == "prefix"
            and not args.provider
            and key not in source.domain.parameters
        ):
            continue
        require(key not in params, f"Duplicate control {key!r}")
        params[key] = value
    if not args.provider:
        if args.draft_model:
            require("drafter" not in params, "Choose a single drafter")
            params["drafter"] = "model"
        if params.get("drafter", "none") != "none":
            params.setdefault("width", 4)
        if params.get("drafter") == "ngram":
            params.setdefault("order", 3)
    bound = source.domain.bind(params)
    space = source.catalog()
    variables = space.family(source.name).domain.parameters
    choice = space.search().choice(source.name, {k: bound[k] for k in variables})
    return source, space, choice


def provider(args):
    source, space, choice = selection(args)
    return source.realize(space, choice)


def contract(args, catalog):
    source, space, choice = selection(args)
    target = source.realize(space, choice)
    spec = target.contract
    result = dict(
        contract=asdict(spec),
        id=spec.id,
        service=spec.service_id,
        transfer=spec.wire_id,
        target=target.device,
        program=source.revision,
        choice=choice.describe(),
        controls=space.family(source.name).domain.describe(),
        observations="provider obligation",
        formal=None,
    )
    if hasattr(target, "state_layout"):
        result["tensor_layout"] = target.state_layout()
    if args.capture:
        result["capture"] = target.capture.describe()
    if args.formal:
        from ..formal.check import check

        result["formal"] = check(space, machine=True)
    if args.rattle_out:
        from ..formal.boundary import emit

        with args.rattle_out.open("x") as f:
            f.write(emit(spec))
        result["rattle"] = str(args.rattle_out)
    return result
