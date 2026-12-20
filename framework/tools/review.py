import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from evolve.library.data import require

from .automerge import REPO, NoRedirect, context, github, identify, origin


def request(org, token, url, sha=None):
    require(re.fullmatch(r"org-[A-Za-z0-9_-]+", org), "Invalid Devin organization ID")
    endpoint = f"https://api.devin.ai/v3/organizations/{org}/pr-reviews"
    data = None
    if sha:
        endpoint += "?" + urllib.parse.urlencode(dict(pr_url=url, commit_sha=sha))
    else:
        data = json.dumps(dict(pr_url=url)).encode()
    call = urllib.request.Request(
        endpoint,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
            "User-Agent": "EVOLVE-framework-review",
        },
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(call, timeout=25) as response:
            return json.loads(response.read(65536))
    except urllib.error.HTTPError as error:
        if sha and error.code == 404:
            return None
        raise RuntimeError(f"Devin Review returned HTTP {error.code}") from None


def current(ticket, api):
    pr = api(f"pulls/{ticket['number']}")
    if pr["state"] != "open" or pr["draft"] or pr["merged"]:
        return False
    actual = identify(pr)
    return actual == {k: ticket[k] for k in actual}


def dispatch(ticket, api, review):
    number = ticket["number"]
    sha = ticket["head"]
    if not current(ticket, api):
        return "stale"
    run = api(f"actions/runs/{ticket['source']}")
    if run["status"] != "completed" or run["conclusion"] not in ("success", "failure", "timed_out"):
        return "stale"
    checked = origin(run)
    if any(ticket[k] != v for k, v in checked.items()):
        return "stale"
    url = f"https://github.com/{REPO}/pull/{number}"
    receipt = review(url, sha)
    existing = receipt is not None
    if not existing:
        if not current(ticket, api):
            return "stale"
        receipt = review(url)
    require(
        receipt["commit_sha"] == sha
        and receipt["pr_number"] == number
        and receipt["repo_path"].lower() == f"github.com/{REPO}".lower(),
        "Devin returned a different PR or revision",
    )
    return "existing" if existing else "requested"


def main():
    env = os.environ
    ticket = context(json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text()), env, routing=True)
    ticket["number"] = int(env["NUMBER"])
    require(ticket["number"] > 0, "Invalid PR number")
    org, key = env.get("DEVIN_ORG_ID"), env.get("DEVIN_API_KEY")
    if not org or not key:
        raise RuntimeError("Set DEVIN_ORG_ID and DEVIN_API_KEY on the devin-review environment")

    def review(url, sha=None):
        return request(org, key, url, sha)

    status = dispatch(ticket, github, review)
    print(f"Devin review {status} on PR {ticket['number']} at {ticket['head']}")


if __name__ == "__main__":
    main()
