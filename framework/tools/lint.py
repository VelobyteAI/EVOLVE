import os
import subprocess
import sys
import tokenize
from pathlib import Path

from evolve.formal.source import check_source
from evolve.library import Catalog
from evolve.library.data import Invalid, require
from evolve.library.manifest import read_package

from .architecture import architecture


def paths():
    raw = subprocess.check_output(["git", "ls-files", "-zo", "--cached", "--exclude-standard"])
    for name in sorted(set(raw.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        if path.exists() or path.is_symlink():
            yield path


def lint(entries):
    count = 0
    packages = []
    for path in entries:
        try:
            require(path.is_file() and not path.is_symlink(), "Expected regular source")
            if path.parts[0] == "library":
                require(
                    len(path.parts) == 2 and not path.stat().st_mode & 0o111, "Expected data-only package"
                )
                packages.append(read_package(path))
            else:
                require(path.stat().st_size <= 2**20, "Source exceeds 1 MiB")
                source = path.read_bytes()
                check_source(path, source)
                architecture(path, source)
            count += 1
        except (ValueError, SyntaxError, OSError, tokenize.TokenError, ImportError) as exc:
            raise Invalid(f"{str(path)!r} {exc}") from exc
    require(packages, "Missing library")
    catalog = Catalog.empty().extend(packages)
    return count, catalog


def main():
    try:
        count, catalog = lint(paths())
        print(f"Checked {count} files and {len(catalog.objects)} declarations at {catalog.id}")
    except (OSError, ValueError) as error:
        print(f"Rejected tree {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
