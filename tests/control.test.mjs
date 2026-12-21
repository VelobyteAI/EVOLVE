import { fixture } from "./fixture.mjs";
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { existsSync, readFileSync } from "node:fs";
import { temporary, identity } from "../framework/host/artifacts.mjs";
import { confirm } from "../framework/ci/sandbox.mjs";
import { route, stage } from "../framework/ci/transition.mjs";
import { approved, needsReview } from "../framework/ci/review.mjs";
import { effective, enabled, identify, verifySource } from "../framework/ci/publication.mjs";
import { collect, text } from "../framework/host/package.mjs";

const policy = JSON.parse(text("framework/ci/policy.json"));
const start = Date.parse("2026-01-01T00:00:00Z");
const base = "a".repeat(40);
const head = "b".repeat(40);
const final = "d".repeat(40);

test("the isolated result must cover the exact additions and every performance claim", () => {
  const extra = "tests/fixtures/measured";
  const image = "e".repeat(64);
  const result = {
    added: ["PassThrough"], base: identity(collect(["library"]).files), proof: image,
    candidate: identity(collect(["library", extra]).files),
    receipt: { image, key: { role: "index", version: "fixture" } },
    state: { engine: image, version: "fixture" },
    measurements: [{ implementation: "PassThrough", passed: true }],
  };
  assert.equal(confirm(".", extra, result), result);
  for (const patch of [
    { added: [] }, { base: image }, { candidate: image }, { measurements: [] }, { proof: "" },
    { state: { engine: image, version: "changed" } },
    { measurements: [{ implementation: "PassThrough", passed: false }] },
    { measurements: [{ implementation: "Other", passed: true }] },
  ]) assert.throws(() => confirm(".", extra, { ...result, ...patch }));
});

test("changes confined to existing library paths require a current owner review", () => {
  const approval = { commit_id: head, state: "APPROVED", user: { id: policy.reviewerId } };
  assert.equal(approved(policy, head, [approval]), true);
  assert.equal(approved(policy, head, []), false);
  assert.equal(approved(policy, base, [approval]), false);
  assert.equal(approved(policy, head, [{ ...approval, user: { id: 0 } }]), false);
  for (const state of ["CHANGES_REQUESTED", "DISMISSED"]) {
    assert.equal(approved(policy, head, [approval, { ...approval, state }]), false);
    assert.equal(approved(policy, head, [{ ...approval, state }, approval]), true);
  }
  assert.throws(() => approved({}, head, [approval]));
});

test("only one exact squash can land", async () => {
  const f = fixture();
  assert.equal(await f.attempt(), final);
  await assert.rejects(f.attempt());
  assert.equal(f.writes.length, 1);
});

test("an installation must deliberately leave the paused state", () => {
  const env = {
    EVOLVE_PRIVATE_PUBLISH: String(policy.repositoryId),
    EVOLVE_STRICT_NO_BYPASS: "1",
    EVOLVE_ADMISSION_PAUSED: "false",
  };
  assert.ok(enabled(policy, env));
  for (const key of Object.keys(env)) {
    for (const value of ["", "true", undefined, "0"]) assert.ok(!enabled(policy, { ...env, [key]: value }));
  }
});

test("stale or unreviewed evidence cannot authorize a write", async () => {
  for (const mutate of [
    (f) => (f.branch.sha = head),
    (f) => (f.receipt.parent = final),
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
    (f) => (f.receipt.evidence = "0".repeat(64)),
    (f) => (f.receipt.worker = "0".repeat(64)),
    (f) => (f.receipt.proof = "0".repeat(64)),
    (f) => (f.receipt.candidate = "0".repeat(64)),
    (f) => (f.receipt.ticket.head = base),
    (f) => (f.receipt.changes = ""),
    (f) => (f.receipt.files = ""),
    (f) => (f.jobs[0].conclusion = "skipped"),
    (f) => (f.jobs[0].head_sha = base),
    (f) => (f.jobs[0].labels = []),
    (f) => (f.jobs[0].name = "report"),
    (f) => f.jobs.pop(),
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
    assert.equal(needsReview(dir, b, commit([old[0]], b)), true);
    assert.equal(needsReview(dir, b, commit([...old, ["other", "100644", "x"]], b)), false);
    assert.equal(needsReview(dir, b, commit([old[0], [old[1][0], "100644", "edited"]], b)), true);
    const decision = route(dir, b, good);
    assert.equal(decision.lane, "library");
    const dest = join(dir, "stage");
    const files = stage(dir, decision, dest);
    const receipt = { files, tree: decision.target, changes: decision.changes };
    verifySource(dir, decision, receipt);
    for (const key of Object.keys(receipt))
      assert.throws(() => verifySource(dir, decision, { ...receipt, [key]: "" }));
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
