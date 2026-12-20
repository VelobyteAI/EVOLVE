import json
import re
import subprocess
from urllib.parse import urlencode

from ..admission import MAX_ADDITIONS, MAX_TOTAL
from ..library.data import canonical, fields, identity, reference, require
from ..library.manifest import package_bytes

UPSTREAM = "VelobyteAI/EVOLVE"
REPOSITORY = 1504251936


def api(path, data=None):
    cmd = ["gh", "api", "--hostname", "github.com", path]
    if data is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    try:
        result = subprocess.run(
            cmd,
            input=canonical(data) if data is not None else b"",
            capture_output=True,
            check=True,
            timeout=30,
        )
    except subprocess.SubprocessError as error:
        raise OSError("GitHub operation failed. Check gh auth status and repository access.") from error
    return json.loads(result.stdout)


def account():
    login = api("user")["login"]
    require(re.fullmatch(r"[a-zA-Z0-9-]{1,39}", login), "Expected a GitHub account")
    return login


def target(login):
    require(login == account(), "GitHub account changed. Disable and enroll again.")
    repo = api("repos/" + UPSTREAM)
    require(repo["id"] == REPOSITORY and repo["default_branch"] == "main", "Repository identity changed")
    if repo.get("permissions", {}).get("push"):
        return UPSTREAM
    fork = login + "/EVOLVE"
    upstream = api("repos/" + fork)["parent"]
    require(upstream["id"] == REPOSITORY, "Fork EVOLVE into the signed-in GitHub account")
    return fork


def file_set(data):
    fields(data, ("base", "records"))
    reference(data["base"])
    records = data["records"]
    require(type(records) is list and 0 < len(records) <= MAX_ADDITIONS, "Invalid contribution batch")
    result = []
    for record in records:
        require(record["kind"] in ("rewrite", "equal", "specialize"), "Unsupported declaration")
        path = "library/" + identity(record)[7:] + ".json"
        result.append(
            dict(path=path, type="blob", mode="100644", content=package_bytes(record).decode("ascii"))
        )
    require(len({r["path"] for r in result}) == len(result), "Repeated declaration")
    require(sum(len(r["content"]) for r in result) <= MAX_TOTAL, "Oversized contribution")
    return result


def previous(pr, branch, source):
    require(pr["base"]["repo"]["id"] == REPOSITORY and pr["base"]["ref"] == "main", "Unexpected target")
    require(pr["head"]["ref"] == branch and pr["head"]["repo"]["full_name"] == source, "Unexpected branch")
    state = "submitted" if pr["state"] == "open" else ("merged" if pr.get("merged_at") else "refused")
    return state, int(pr["number"])


def status(key, number, login, source):
    require(account() == login, "GitHub account changed")
    pr = api(f"repos/{UPSTREAM}/pulls/{int(number)}")
    return previous(pr, label(key, login), source)


def label(key, login):
    return f"codex/evolve-{login}-{reference(key)[7:]}"


def publish(data, key, login, source):
    files = file_set(data)
    require(source == target(login), "Repository access changed. Confirm the new destination.")
    branch = label(key, login)
    owner = source.split("/")[0]
    dest = "repos/" + UPSTREAM
    src = "repos/" + source
    query = urlencode(dict(head=owner + ":" + branch, state="all", base="main"))
    matches = api(dest + "/pulls?" + query)
    require(len(matches) <= 1, "Ambiguous PR")
    if matches:
        return previous(matches[0], branch, source)
    base = api(dest + "/git/ref/heads/main")["object"]["sha"]
    parent = api(dest + "/git/commits/" + base)["tree"]["sha"]
    refs = api(src + "/git/matching-refs/heads/" + branch)
    require(len(refs) <= 1, "Ambiguous branch")
    title = "Extend the EVOLVE library with checked declarations"
    if refs:
        require(refs[0]["ref"] == "refs/heads/" + branch, "Different branch already exists")
        revision = api(src + "/git/commits/" + refs[0]["object"]["sha"])
        require([r["sha"] for r in revision["parents"]] == [base], "Submission branch is stale")
    tree = api(src + "/git/trees", dict(base_tree=parent, tree=files))["sha"]
    if tree == parent:
        return "duplicate", None
    if refs:
        require(revision["tree"]["sha"] == tree, "Submission branch was modified")
    else:
        commit = api(src + "/git/commits", dict(message=title, tree=tree, parents=[base]))
        api(src + "/git/refs", dict(ref="refs/heads/" + branch, sha=commit["sha"]))
    head = branch if source == UPSTREAM else owner + ":" + branch
    pr = api(
        dest + "/pulls", dict(title=title, head=head, base="main", body="Submitted from the EVOLVE CLI.")
    )
    return previous(pr, branch, source)
