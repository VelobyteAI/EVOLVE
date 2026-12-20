import argparse
import re
import subprocess
import sys
import tokenize

from evolve.library import Catalog
from evolve.library.data import canonical, digest, parse, require
from evolve.library.manifest import package_bytes

from .architecture import audit
from .architecture.snapshot import objects, snapshot, working
from .architecture.snapshot import paths as paths


def verify(candidate, base=None):
    files = candidate.files
    packages = []
    for path, data in files.items():
        if path.startswith("library/"):
            require(
                re.fullmatch(r"library/[a-f0-9]{64}\.json", path), f"Expected a data-only package at {path}"
            )
            raw = parse(data)
            require(data == package_bytes(raw), f"Noncanonical package {path}")
            require(path == f"library/{digest(canonical(raw))[7:]}.json", f"Wrong content address {path}")
            packages.append(raw)
    require(packages, "Missing library")
    audit.tree(files, base)
    return len(files), Catalog.empty().extend(packages)


def lint(entries):
    return verify(working(entries))


def options(parser):
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--staged", action="store_true", help="inspect the index bytes and modes")
    source.add_argument("--tree", help="inspect an exact commit or tree hash")
    parser.add_argument("--base", help="compare protected signatures with this prior commit or tree")
    parser.add_argument("--full", action="store_true", help="check every source and every declaration")


def run(args):
    candidate = snapshot(args)
    base = objects(args.base) if args.base else None
    count, catalog = verify(candidate, base)
    print(
        f"Checked {count} files in {candidate.label} and {len(catalog.objects)} declarations at {catalog.id}"
    )


ERRORS = (
    ImportError,
    KeyError,
    TypeError,
    SyntaxError,
    ValueError,
    OSError,
    RuntimeError,
    tokenize.TokenError,
    subprocess.SubprocessError,
)


def main():
    parser = argparse.ArgumentParser(description="Verify EVOLVE architecture and declaration policy")
    options(parser)
    try:
        run(parser.parse_args())
    except ERRORS as error:
        print(f"Rejected tree {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
