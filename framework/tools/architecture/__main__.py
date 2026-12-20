import argparse
import sys

from evolve.gate import git

from .. import lint
from .policy import Policy
from .snapshot import objects, snapshot


def inspect(args):
    current = snapshot(args)
    policy = Policy(current.files)
    if args.command == "owners":
        if args.glossary:
            for name, role in sorted(policy.roles.items()):
                print(f"{name}  {role.purpose}")
            return
        query = (args.term or "").lower()
        found = False
        for role in sorted(policy.roles.values(), key=lambda r: r.name):
            if query in repr(role).lower():
                found = True
                print(f"{role.name}  {role.purpose}")
                for path in role.shapes:
                    print(f"  {path}")
                for grant in sorted(role.access):
                    print(f"  → {grant}")
        if not found:
            raise ValueError("No matching owner")
        return
    if args.command == "tree":
        for path, owner in sorted(policy.inventory(current.files).items()):
            print(f"{owner.role.name:20} {path}")
        return
    if not args.base:
        args.base = git(".", "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    before = objects(args.base)
    for path in sorted(before.files.keys() | current.files.keys()):
        if before.files.get(path) != current.files.get(path):
            operation = "A" if path not in before.files else "D" if path not in current.files else "M"
            role = policy.owner(path).role.name if operation != "D" else "removed"
            print(f"{operation} {role:20} {path}")


def main():
    parser = argparse.ArgumentParser(description="Inspect the EVOLVE design and verify its sources")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "review", "tree", "owners"):
        sub = commands.add_parser(name)
        lint.options(sub)
        if name == "owners":
            sub.add_argument("term", nargs="?")
            sub.add_argument("--glossary", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "check":
            lint.run(args)
        else:
            inspect(args)
    except lint.ERRORS as error:
        print(f"Architecture check failed {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
