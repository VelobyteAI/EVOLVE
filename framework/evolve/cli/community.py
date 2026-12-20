from ..participation.outbox import configure


def add_commands(cmds):
    cmd = cmds.add_parser("community", help="manage optional community participation")
    cmd.add_argument("action", choices=("notice", "enable", "status", "sync", "disable"))
    cmd.add_argument("--endpoint", help="HTTPS service root")
    cmd.add_argument("--accept", help="exact digest printed by community notice")
    cmd.add_argument("--share", choices=("all", "contributions", "measurements"))
    cmd.set_defaults(callback=run)


def run(args, catalog=None):
    return configure(args.action, endpoint=args.endpoint, scope=args.share, notice=args.accept)
