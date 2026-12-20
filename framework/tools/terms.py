import json
import os
from pathlib import Path

from evolve.cli.community import VERSION
from evolve.library.data import require


def accepted(pr):
    body = pr.get("body")
    if not isinstance(body, str):
        return False
    markers = [line.strip() for line in body.splitlines() if line.strip().startswith("EVOLVE-Terms:")]
    return markers == ["EVOLVE-Terms: " + VERSION]


def active(env):
    return env.get("EVOLVE_ADMISSION_PAUSED", "").lower() in ("", "0", "false")


def main():
    if os.environ["GITHUB_EVENT_NAME"] == "pull_request":
        pr = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["pull_request"]
        require(accepted(pr), f"Read the sharing terms and append EVOLVE-Terms: {VERSION} to the PR body")


if __name__ == "__main__":
    main()
