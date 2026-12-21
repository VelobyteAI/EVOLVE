import assert from "node:assert/strict";
import { decision, identify, publish } from "../framework/ci/publication.mjs";
import { text } from "../framework/host/package.mjs";

const policy = JSON.parse(text("framework/ci/policy.json"));

export function fixture({
  base = "a".repeat(40),
  head = "b".repeat(40),
  tree = "c".repeat(40),
  final = "d".repeat(40),
  start = Date.parse("2026-01-01T00:00:00Z"),
  merge,
} = {}) {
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
  const receipt = decision(structuredClone(ticket), { target: tree, changes: "a".repeat(64) }, "f".repeat(64), {
    base: "b".repeat(64), candidate: "c".repeat(64), proof: "e".repeat(64),
    state: { version: "d".repeat(64), engine: "3".repeat(64) }, receipt: {}, measurements: [],
  }, start + 500, start + 3000);
  const branch = { sha: base };
  const merged = { sha: final, commit: { tree: { sha: tree } }, parents: [{ sha: base }] };
  const candidate = { sha: head, commit: { tree: { sha: tree } } };
  const jobs = policy.checks.map((name) => ({
    name, run_id: trigger.id, head_sha: head, status: "completed", conclusion: "success",
    labels: [policy.runner],
  }));
  const replies = {
    "": repo,
    ["commits/" + policy.branch]: branch,
    "pulls/27": pr,
    "actions/runs/85": trigger,
    "actions/runs/86": controller,
    "actions/runs/85/attempts/1/jobs": { total_count: jobs.length, jobs },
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
      if (merge) {
        final = merge(body);
        replies["commits/" + final] = {
          sha: final, commit: { tree: { sha: tree } }, parents: [{ sha: base }],
        };
      }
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
    jobs,
    receipt,
    branch,
    merged,
    candidate,
    writes,
    attempt: (now = start + 4000) => publish(policy, ticket, receipt, api, () => now),
  };
}
