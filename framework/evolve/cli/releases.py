from ..library.data import require
from ..library.releases import update
from ..library.store import Store


def add_commands(cmds):
    p = cmds.add_parser("sync", help="import a pinned complete or incremental library into --store")
    p.add_argument("source", help="local export or operator-selected HTTPS URL")
    p.add_argument("--revision", required=True, help="trusted destination snapshot ID")
    p.add_argument("--base", help="require this current store revision")
    p.set_defaults(callback=synchronize)


def synchronize(args, _):
    require(args.store and not args.expected, "Use --store and --revision for sync")
    return update(Store(args.store), args.source, args.revision, base=args.base)
