import argparse
import json
import os
from pathlib import Path

from evolve.formal.rattle import REVISION, fingerprint, validate_recipe
from evolve.library.data import canonical, digest, identity, reference, require


def sources():
    root = Path(__file__).parents[1] / "native" / "rattle"
    paths = sorted(
        p
        for p in root.rglob("*")
        if not any(t.startswith("bazel-") for t in p.relative_to(root).parts)
        and p.name != "MODULE.bazel.lock"
        and p.suffix != ".md"
        and p.is_file()
    )
    return identity({p.relative_to(root).as_posix(): fingerprint(p) for p in paths})


def describe(root):
    return dict(
        revision=REVISION,
        source=sources(),
        compiler=fingerprint(root / "sdk/rattle"),
        sdk=fingerprint(root / "sdk/release.json"),
        controller=fingerprint(root / "controller"),
        matcher=fingerprint(root / "matcher-rattle"),
    )


def prepare(root, pin=None):
    root = root.resolve(strict=True)
    require(not any(c in str(root) for c in "\r\n"), "Invalid toolchain location")
    path = root / "kit.json"
    if pin:
        raw = path.read_bytes()
        require(digest(raw) == reference(pin), "Unapproved proof kit")
        spec = json.loads(raw)
        require(spec == describe(root), "Stale build or executable")
    else:
        spec = describe(root)
        raw = canonical(spec)
        with path.open("xb") as f:
            f.write(raw)
    validate_recipe(json.loads((root / "sdk/release.json").read_bytes())["actions"])
    values = {
        "EVOLVE_RATTLE_SDK": root / "sdk",
        "EVOLVE_RATTLE_SDK_ID": spec["sdk"],
        "EVOLVE_PROOF_CONTROLLER": root / "controller",
        "EVOLVE_PROOF_CONTROLLER_ID": spec["controller"],
        "EVOLVE_PROOF_KIT_ID": digest(raw),
        "VS_CONTROLLER": root / "controller",
        "VS_MATCHER_RATTLE": root / "matcher-rattle",
    }
    print("Verified proof kit", digest(raw))
    if os.environ.get("GITHUB_ENV"):
        with Path(os.environ["GITHUB_ENV"]).open("a") as out:
            for key, value in values.items():
                print(key, value, sep="=", file=out)
    return values


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create", action="store_true")
    group.add_argument("--expected")
    args = parser.parse_args()
    prepare(args.folder, args.expected)
