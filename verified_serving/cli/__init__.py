"""Single offline command line for users, optimizers and package authors."""

import argparse
import json
import sys
from pathlib import Path

from .. import __version__
from ..library import Catalog, Store, export, restore
from ..library.manifest import directory
from . import author, run, search


def parser():
    root = argparse.ArgumentParser(
        prog="verified-serving", description="Explore verified bindings or run a local serving workload."
    )
    root.add_argument("--version", action="version", version=__version__)
    sources = root.add_mutually_exclusive_group()
    sources.add_argument("--packages", type=Path, help="use a complete contribution directory")
    sources.add_argument("--store", type=Path, help="open a local catalogue DB")
    sources.add_argument("--snapshot", type=Path, help="load a stable export with --expected")
    root.add_argument("--expected", help="pinned snapshot ID for import")
    cmds = root.add_subparsers(dest="command", required=True)
    cmds.add_parser("list", help="discover families, hashes, parameters and presets")
    q = cmds.add_parser("inspect", help="resolve a name or historical hash with its evidence")
    q.add_argument("entry")
    q.add_argument("--parameters", type=json.loads, default={})
    q = cmds.add_parser(
        "inspect-installation", help="verify a saved installation record without loading the model"
    )
    q.add_argument("directory", type=Path)
    q.add_argument("id", help="trusted installation ID including sha256:")
    q.add_argument("--full", action="store_true", help="include the full executable descriptions")
    q = cmds.add_parser("export", help="write an offline snapshot")
    q.add_argument("path", type=Path)
    for module in (author, search, run):
        module.add_commands(cmds)
    return root


def select(args):
    if args.packages:
        return Catalog.empty().extend(directory(args.packages))
    if args.snapshot:
        return restore(args.snapshot, expected=args.expected)
    if args.store:
        return Store(args.store).load(args.expected)
    return Catalog.bundled()


def dispatch(args):
    if args.command == "inspect-installation":
        from ..runtime.installation import describe

        return describe(args.directory, args.id, full=args.full)
    if args.store and args.command == "inspect":
        with Store(args.store).discover(args.expected) as pinned:
            return pinned.inspect(args.entry, args.parameters)
    if args.store and args.command == "match" and not args.native:
        with Store(args.store).discover(args.expected) as pinned:
            return list(
                pinned.match(
                    args.program, start=args.start, facts=args.fact, pending=args.pending, limit=args.limit
                )
            )
    if getattr(args, "restore", None) and not getattr(args, "refine", False):
        return args.callback(args, None)
    catalog = select(args)
    if args.command == "list":
        return dict(
            snapshot=catalog.id,
            families=[
                dict(f.describe(), preset=f.id in catalog.presets)
                for f in sorted(catalog.families.values(), key=lambda x: x.name)
            ],
        )
    if args.command == "inspect":
        return catalog.inspect(args.entry, args.parameters)
    if args.command == "export":
        export(catalog, args.path)
        return dict(snapshot=catalog.id, path=str(args.path))
    return args.callback(args, catalog)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = dispatch(args)
        if result is not None:
            print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    except (OSError, RuntimeError, ValueError, ImportError, TypeError) as error:
        print(f"verified-serving: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0
