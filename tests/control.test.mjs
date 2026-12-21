import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { existsSync, readFileSync } from "node:fs";
import { identity, temporary } from "../framework/host/artifacts.mjs";
import { route, stage } from "../framework/ci/transition.mjs";
import { effective, identify, publish } from "../framework/ci/publication.mjs";
import { text } from "../framework/host/package.mjs";

const policy = JSON.parse(text("framework/ci/policy.json"));
const start = Date.parse("2026-01-01T00:00:00Z");
const base = "a".repeat(40);
const head = "b".repeat(40);
const tree = "c".repeat(40);
const final = "d".repeat(40);

function fixture() {
  const repo = {
    id: policy.repositoryId,
    owner: { id: policy.ownerId },
    full_name: policy.repository,
    private: true,
    fork: false,
    default_branch: policy.branch,
    allow_squash_merge: true,
  };
  const pr = {
    number: 27,
    id: 819,
    head: { repo, sha: head },
    base: { repo, ref: policy.branch, sha: base },
    draft: false,
    state: "open",
  };
  const trigger = {
    id: 85,
    event: "pull_request",
    path: ".github/workflows/verify.yml",
    created_at: new Date(start).toISOString(),
    conclusion: "success",
    status: "completed",
    run_attempt: 1,
    head_sha: head,
    head_repository: repo,
    pull_requests: [pr],
  };
  const controller = {
    id: 86,
    path: ".github/workflows/admit.yml",
    run_attempt: 1,
    event: "workflow_run",
    head_sha: base,
    status: "in_progress",
  };
  const env = {
    GITHUB_EVENT_NAME: "workflow_run",
    GITHUB_RUN_ATTEMPT: "1",
    GITHUB_REPOSITORY: policy.repository,
    GITHUB_REF: "refs/heads/" + policy.branch,
    GITHUB_RUN_ID: "86",
    GITHUB_SHA: base,
    GITHUB_WORKFLOW_REF: policy.repository + "/" + controller.path + "@refs/heads/" + policy.branch,
  };
  const event = { workflow_run: trigger, action: "completed", repository: repo };
  const rules = [
    "deletion",
    "non_fast_forward",
    "required_linear_history",
    "pull_request",
    "required_status_checks",
  ].map((type) => ({
    type,
    ruleset_id: policy.ruleset,
    parameters: {
      require_code_owner_review: true,
      dismiss_stale_reviews_on_push: true,
      required_review_thread_resolution: true,
      allowed_merge_methods: ["squash"],
      strict_required_status_checks_policy: true,
      required_status_checks: policy.checks.map((context) => ({ context, integration_id: 15368 })),
    },
  }));
  const ticket = identify(policy, env, event);
  const receipt = {
    verification: identity(ticket),
    tree,
    evidence: "e".repeat(64),
    started: start + 500,
    ended: start + 3000,
  };
  const branch = { sha: base };
  const merged = { sha: final, commit: { tree: { sha: tree } }, parents: [{ sha: base }] };
  const candidate = { sha: head, commit: { tree: { sha: tree } } };
  const replies = {
    "": repo,
    ["commits/" + policy.branch]: branch,
    "pulls/27": pr,
    "actions/runs/85": trigger,
    "actions/runs/86": controller,
    ["rules/branches/" + policy.branch]: rules,
    ["commits/" + final]: merged,
    ["commits/" + head]: candidate,
  };
  const writes = [];
  async function api(path, body) {
    if (body) {
      assert.equal(path, "pulls/27/merge");
      assert.equal(body.sha, head);
      assert.equal(body.merge_method, "squash");
      writes.push(body);
      pr.state = "closed";
      branch.sha = final;
      return { sha: final, merged: true };
    }
    assert.ok(replies[path]);
    return replies[path];
  }
  return {
    repo,
    pr,
    trigger,
    controller,
    env,
    event,
    rules,
    ticket,
    receipt,
    branch,
    merged,
    candidate,
    writes,
    attempt: (now = start + 4000) => publish(policy, ticket, receipt, api, () => now),
  };
}

test("only one exact squash can land", async () => {
  const f = fixture();
  assert.equal(await f.attempt(), final);
  await assert.rejects(f.attempt());
  assert.equal(f.writes.length, 1);
});

test("stale or unreviewed evidence cannot authorize a write", async () => {
  for (const mutate of [
    (f) => (f.branch.sha = head),
    (f) => (f.pr.head.sha = base),
    (f) => (f.pr.draft = true),
    (f) => (f.pr.state = "closed"),
    (f) => (f.pr.base.sha = head),
    (f) => (f.repo.private = false),
    (f) => (f.repo.fork = true),
    (f) => f.repo.id++,
    (f) => f.trigger.run_attempt++,
    (f) => f.controller.run_attempt++,
    (f) => (f.controller.status = "completed"),
    (f) => (f.trigger.conclusion = "failure"),
    (f) => (f.ticket.policy = "other"),
    (f) => (f.receipt.started = start - 1),
    (f) => (f.receipt.verification = "foreign"),
    (f) => (f.receipt.evidence = ""),
    (f) => f.rules.splice(0, 1),
    (f) => (f.candidate.commit.tree.sha = base),
    (f) => (f.receipt.tree = base),
    (f) => (f.candidate.sha = base),
    (f) => (f.rules[4].parameters.strict_required_status_checks_policy = false),
    (f) => (f.rules[4].parameters.required_status_checks[0].integration_id = 0),
    (f) => (f.rules[3].parameters.require_code_owner_review = false),
  ]) {
    const f = fixture();
    mutate(f);
    await assert.rejects(f.attempt(), undefined, String(mutate));
    assert.equal(f.writes.length, 0);
  }
  const f = fixture();
  await assert.rejects(f.attempt(start + 600001));
  assert.equal(f.writes.length, 0);
});

test("only the installation's own trigger can initiate a decision", () => {
  for (const mutate of [
    (f) => (f.env.GITHUB_RUN_ATTEMPT = "2"),
    (f) => (f.event.action = "requested"),
    (f) => (f.repo.fork = true),
    (f) => (f.env.GITHUB_REF = "refs/heads/topic"),
    (f) => (f.env.GITHUB_WORKFLOW_REF = "other"),
    (f) => (f.trigger.path = "other"),
    (f) => f.trigger.pull_requests.push(f.pr),
    (f) => (f.trigger.event = "push"),
    (f) => (f.pr.head.repo = { id: 123 }),
    (f) => (f.pr.base.sha = final),
  ]) {
    const f = fixture();
    mutate(f);
    assert.throws(() => identify(policy, f.env, f.event));
  }
  assert.throws(() => effective(policy, []));
});

test("unexpected merge tree is never reported as a success", async () => {
  const f = fixture();
  f.merged.commit.tree.sha = head;
  await assert.rejects(f.attempt());
  assert.equal(f.writes.length, 1);
});

function repository(dir) {
  const env = {
    PATH: process.env.PATH,
    HOME: dir,
    GIT_AUTHOR_NAME: "Local",
    GIT_AUTHOR_EMAIL: "test@example.invalid",
    GIT_COMMITTER_NAME: "Local",
    GIT_COMMITTER_EMAIL: "test@example.invalid",
  };
  const git = (args, input) =>
    execFileSync("git", args, { cwd: dir, env, input, encoding: "utf8" }).trim();
  git(["init", "--bare", "-q"]);
  return (files, parent) => {
    git(["read-tree", "--empty"]);
    for (const [file, mode, source] of files) {
      const blob = git(["hash-object", "-w", "--stdin"], source);
      git(["update-index", "--add", "--cacheinfo", mode, blob, file]);
    }
    const tree = git(["write-tree"]);
    return git(["commit-tree", tree, "-m", "test", ...(parent ? ["-p", parent] : [])]);
  };
}

test("classify before reading proposal bytes", () =>
  temporary((dir) => {
    const commit = repository(dir);
    const old = [
      ["framework/guard", "100644", "policy"],
      ["library/First/operation.antt", "100644", "prior"],
    ];
    const file = ["library/Next/operation.antt", "100644", "content"];
    const b = commit(old);
    const good = commit([...old, file], b);
    const decision = route(dir, b, good);
    assert.equal(decision.lane, "library");
    const dest = join(dir, "stage");
    stage(dir, decision, dest);
    assert.equal(readFileSync(join(dest, "Next/operation.antt"), "utf8"), "content");
    assert.ok(!existsSync(join(dest, "First")));
    for (const next of [
      [file],
      [...old, file, ["outside", "100644", "x"]],
      [...old, [file[0], "120000", "link"]],
      [...old, [file[0], "100755", "x"]],
      [...old, ["library/First/body.rt", "100644", "x"]],
      [...old, ["library/Next/code.js", "100644", "x"]],
      [...old, ["library/Bad\nName/body.rt", "100644", "x"]],
    ])
      assert.equal(route(dir, b, commit(next, b)).lane, "human");
    assert.equal(route(dir, b, commit([...old, file], good)).lane, "library");
    const stale = commit([...old, ["library/Late/body.rt", "100644", "later"]], b);
    assert.throws(() =>
      route(dir, stale, commit([...old, file, ["library/Late/body.rt", "100644", "later"]], b)),
    );
  }));
