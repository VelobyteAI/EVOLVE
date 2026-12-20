import sys
from pathlib import Path

from evolve.gate import git, tree_id
from evolve.library.data import require

from .policy import ROOT, Policy


def ownership(policy):
    automatic = [role for role in policy.roles.values() if role.review == "machine"]
    require(
        len(automatic) == 1 and automatic[0].name == "declarations",
        "Only the declaration role can be automatic",
    )
    lines = ["* @kadenvelobyte"]
    for pattern in automatic[0].shapes:
        require(
            pattern.endswith("/*.json") and pattern.count("*") == 1 and "{" not in pattern,
            "Invalid automatic scope",
        )
        lines.append("/" + pattern)
    return ("\n".join(lines) + "\n").encode("ascii")


def protected():
    root = Path(__file__).resolve().parents[3]
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / ROOT).rglob("*.toml")}
    policy = Policy(files)
    require(
        (root / ".github/CODEOWNERS").read_bytes() == ownership(policy),
        "Review policy and CODEOWNERS disagree",
    )
    return policy


def classify(policy, paths):
    found = False
    for path in paths:
        owner = policy.lookup(path)
        if owner is None or owner.role.review != "machine":
            return "framework"
        found = True
    return "library" if found else "framework"


def lane(base, candidate):
    before = tree_id(".", base)
    after = tree_id(".", candidate)
    raw = git(
        ".",
        "diff-tree",
        "-r",
        "--no-commit-id",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--name-only",
        "-z",
        before,
        after,
        "--",
    )
    return classify(protected(), (path.decode("ascii", "replace") for path in raw.split(b"\0") if path))


if __name__ == "__main__":
    _, base, candidate = sys.argv
    print(lane(base, candidate))
