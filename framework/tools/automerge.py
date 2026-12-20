import json
import os
import re
import time
import urllib.request
from pathlib import Path

from evolve.gate import checker_id, git, preflight
from evolve.library.data import identity, require

from .architecture.routing import lane
from .isolation import evaluate

REPO = "VelobyteAI/EVOLVE"
REPO_ID = 1504251936
BRANCH = "main"
CHECKS = {"report", "framework"}
ACTIONS = 15368


def active(env):
    return env.get("EVOLVE_ADMISSION_PAUSED", "").lower() in ("", "0", "false")


def oid(value):
    require(re.fullmatch("[0-9a-f]{40}", value), "Invalid GitHub object ID")
    return value


def identify(pr):
    number = pr["number"]
    base = pr["base"]
    require(type(number) is int and number > 0, "Invalid PR number")
    require(pr["state"] == "open" and pr["draft"] is False, "PR must be ready")
    require(base["repo"]["id"] == REPO_ID and base["repo"]["full_name"] == REPO, "Wrong repo")
    require(base["ref"] == BRANCH, "Wrong target")
    return dict(repo=REPO_ID, number=number, base=oid(base["sha"]), head=oid(pr["head"]["sha"]))


def origin(run):
    require(run["event"] == "pull_request", "Expected PR verification")
    require(run["path"] == ".github/workflows/verify.yml", "Unexpected workflow")
    require(run["status"] == "completed" and run["repository"]["id"] == REPO_ID, "Unexpected source")
    for key in ("id", "run_attempt"):
        require(type(run[key]) is int and run[key] > 0, "Missing run identity")
    return dict(source=run["id"], source_attempt=run["run_attempt"], head=oid(run["head_sha"]))


def source(run):
    require(run["conclusion"] == "success", "CI did not pass")
    return origin(run)


def context(body, env, *, routing=False):
    require(env["GITHUB_EVENT_NAME"] == "workflow_run", "Expected a trusted workflow")
    require(body["repository"]["id"] == REPO_ID and env["GITHUB_REPOSITORY"] == REPO, "Wrong repo")
    require(env["GITHUB_REF"] == "refs/heads/main", "Unexpected default branch")
    return dict(
        repo=REPO_ID,
        base=oid(env["GITHUB_SHA"]),
        **(origin if routing else source)(body["workflow_run"]),
        run=int(env["GITHUB_RUN_ID"]),
        attempt=int(env["GITHUB_RUN_ATTEMPT"]),
        checker=checker_id(),
    )


def select(target, api):
    candidates = api(f"commits/{target['head']}/pulls")
    require(type(candidates) is list and len(candidates) < 30, "Incomplete PR lookup")
    matches = [
        p
        for p in candidates
        if p["state"] == "open"
        and p["draft"] is False
        and p["base"]["ref"] == BRANCH
        and p["head"]["sha"] == target["head"]
    ]
    if not matches:
        return None
    require(len(matches) == 1, "Ambiguous PR")
    info = identify(matches[0])
    require(info["base"] == target["base"], "PR base changed")
    return info["number"]


def merge_tree(repo, target):
    candidate = "refs/verified/merge"
    raw = git(repo, "cat-file", "commit", candidate).split(b"\n\n", 1)[0]
    parents = [line[7:].decode("ascii") for line in raw.splitlines() if line.startswith(b"parent ")]
    require(parents == [target["base"], target["head"]], "Synthetic merge changed")
    return git(repo, "rev-parse", candidate + "^{tree}").decode().strip()


def checked_merge(repo, target):
    require(
        merge_tree(repo, target) == git(repo, "rev-parse", target["head"] + "^{tree}").decode().strip(),
        "Refresh the PR branch before admission",
    )


def prove(target, directory="."):
    result = evaluate(directory, target["base"], target["head"])
    require(result["decision"] == "library-pass", "Not admitted")
    require(
        result["base"] == target["base"] and result["candidate"] == target["head"], "Wrong proof inputs"
    )
    proof = result["evidence"]
    from evolve.formal.attest import execution, verify

    verify(proof, os.environ.get("EVOLVE_RATTLE_SDK_ID"))
    require(result["checker"] == target["checker"], "Checker mismatch")
    require(
        proof["snapshot"] == result["snapshot"] and proof["checked"] == result["additions"], "Unbound proof"
    )
    require(
        proof["admission"] == dict(previous=result["previous"], gains=result["gains"]), "Missing gain proof"
    )
    sampled = {row["record"] for row in result["reference"]["samples"]}
    require(
        sampled and sampled == set(result["additions"]) and proof["obligations"] > 0,
        "Incomplete reference evidence",
    )
    execution(proof, result["reference"])
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_run":
        controller = result["reference"].get("controller", {})
        require(
            controller.get("kit")
            and controller["kit"] == os.environ.get("EVOLVE_PROOF_KIT_ID")
            and controller.get("checked", 0) > 0,
            "AnTT controller evidence required",
        )
    print(json.dumps(result, sort_keys=True))
    return dict(**target, tree=oid(result["tree"]), evidence=identity(result))


def protections(rules):
    kinds = {r["type"] for r in rules}
    require({"non_fast_forward", "deletion", "pull_request"} <= kinds, "Missing protection")
    requests = [item.get("parameters", {}) for item in rules if item["type"] == "pull_request"]
    require(
        any(
            settings.get("require_code_owner_review") is True
            and settings.get("dismiss_stale_reviews_on_push") is True
            and settings.get("allowed_merge_methods") == ["squash"]
            and settings.get("required_review_thread_resolution") is True
            for settings in requests
        ),
        "Missing owner review or squash controls",
    )
    for rule in rules:
        if rule["type"] != "required_status_checks":
            continue
        params = rule["parameters"]
        checks = {
            c["context"] for c in params["required_status_checks"] if c.get("integration_id") == ACTIONS
        }
        if params["strict_required_status_checks_policy"] is True and CHECKS <= checks:
            return
    raise RuntimeError("Strict GitHub Actions checks are required")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def github(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{path}",
        data=data,
        method="PUT" if data else "GET",
        headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "EVOLVE-admission",
        },
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
        return json.load(response)


def publish(target, receipt, api=github, pause=time.sleep):
    ticket = dict(receipt)
    tree = oid(ticket.pop("tree"))
    evidence = ticket.pop("evidence")
    require(re.fullmatch("sha256:[0-9a-f]{64}", evidence) and ticket == target, "Stale receipt")
    number = target["number"]
    head, base = target["head"], target["base"]
    resource = f"pulls/{number}"
    require(api(f"git/commits/{head}")["tree"]["sha"] == tree, "Wrong head tree")
    for _ in range(48):
        pr = api(resource)
        current = identify(pr)
        require(current == {k: target[k] for k in current}, "PR changed")
        require(pr["merged"] is False and pr["mergeable"] is not False, "Not mergeable")
        require(pr["mergeable_state"] != "behind", "Update the branch for fresh verification")
        if pr["mergeable"] is True and pr["mergeable_state"] == "clean":
            break
        pause(10)
    else:
        raise TimeoutError("PR remains blocked")
    protections(api("rules/branches/main"))
    run = api(f"actions/runs/{target['source']}")
    current_run = source(run)
    linked = run.get("pull_requests", [])
    require(not linked or any(pr["number"] == number for pr in linked), "Source run belongs to another PR")
    require(current_run == {key: target[key] for key in current_run}, "Stale verification attempt")
    require(api("git/ref/heads/main")["object"]["sha"] == base, "Base moved")
    result = api(
        resource + "/merge",
        dict(
            sha=head,
            merge_method="squash",
            commit_title=f"Admit verified library contribution (#{number})",
            commit_message=(
                f"Base {base}\nHead {head}\nTree {tree}\nReceipt {evidence}"
                f"\nChecker {target['checker']}\nVerification {target['source']}.{target['source_attempt']}"
                f"\nAdmission {target['run']}.{target['attempt']}"
            ),
        ),
    )
    require(result["merged"] is True, "GitHub declined the merge")
    commit = oid(result["sha"])
    landed = api(f"git/commits/{commit}")
    require(
        [p["sha"] for p in landed["parents"]] == [base] and landed["tree"]["sha"] == tree,
        "Post-merge audit failed. Suspend publication and inspect the merge.",
    )
    print(f"Merged PR #{number} as {commit}, verified tree {tree}")


def prepare(target, passed, enabled):
    tree = merge_tree(".", target)
    if lane(target["base"], tree) == "framework":
        return "review"
    if not passed or not enabled:
        return None
    checked_merge(".", target)
    result = preflight(".", target["base"], target["head"])
    require(result["decision"] == "proof-required", "No eligible contribution")
    return "eligible"


def main():
    env = os.environ
    body = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    routing = "RECEIPT" not in env and ("NUMBER" not in env or env.get("PREFLIGHT") == "1")
    require(routing or active(env), "Admission is paused")
    target = context(body, env, routing=routing)
    require(git(".", "rev-parse", "HEAD").decode().strip() == target["base"], "Wrong checkout")
    if "RECEIPT" in env:
        number = select(target, github)
        require(number is not None, "PR changed")
        publish(dict(**target, number=number), json.loads(env["RECEIPT"]))
    elif "NUMBER" in env:
        target["number"] = int(env["NUMBER"])
        if env.get("PREFLIGHT") == "1":
            choice = prepare(target, body["workflow_run"]["conclusion"] == "success", active(env))
            if choice:
                with open(env["GITHUB_OUTPUT"], "a") as f:
                    print("eligible=yes" if choice == "eligible" else f"review={target['number']}", file=f)
            return
        checked_merge(".", target)
        result = prove(target)
        if result:
            with open(env["GITHUB_OUTPUT"], "a") as f:
                print("receipt=" + json.dumps(result, sort_keys=True), file=f)
    else:
        number = select(target, github)
        if number is not None:
            with open(env["GITHUB_OUTPUT"], "a") as f:
                print(f"number={number}", file=f)


if __name__ == "__main__":
    main()
