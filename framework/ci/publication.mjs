import { execFileSync } from "node:child_process";
import { appendFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { requireThat, text } from "../host/package.mjs";
import { identity, temporary } from "../host/artifacts.mjs";
import { oid, route, stage } from "./transition.mjs";
import { sandbox } from "./sandbox.mjs";
import { benchmark, message } from "../host/history.mjs";

const workflow = ".github/workflows/verify.yml";
const controller = ".github/workflows/admit.yml";

export function enabled(policy, env) {
  return env.EVOLVE_ADMISSION_PAUSED === "false" &&
    env.EVOLVE_PRIVATE_PUBLISH === String(policy.repositoryId) &&
    env.EVOLVE_STRICT_NO_BYPASS === "1";
}

export function verifySource(repo, ticket, receipt) {
  const current = route(repo, ticket.base, ticket.head);
  requireThat(current.lane === "library" && current.target === receipt.tree &&
    current.changes === receipt.changes, "Unverified source transition");
  const files = temporary((dir) => stage(repo, current, join(dir, "candidate")));
  requireThat(files === receipt.files, "Candidate bytes differ from verification");
}

export function effective(policy, rules) {
  const active = rules.filter((r) => r.ruleset_id === policy.ruleset);
  for (const name of [
    "deletion",
    "non_fast_forward",
    "required_linear_history",
    "pull_request",
    "required_status_checks",
  ]) {
    requireThat(
      active.some((r) => r.type === name),
      "Missing protection " + name,
    );
  }
  const pr = active.find((r) => r.type === "pull_request").parameters;
  requireThat(
    pr.require_code_owner_review === true &&
      pr.dismiss_stale_reviews_on_push === true &&
      pr.required_review_thread_resolution === true &&
      pr.allowed_merge_methods?.length === 1 &&
      pr.allowed_merge_methods[0] === "squash",
    "Review protections are incomplete",
  );
  const checks = active.find((r) => r.type === "required_status_checks").parameters;
  requireThat(
    checks.strict_required_status_checks_policy === true &&
      policy.checks.every((context) =>
        checks.required_status_checks.some((c) => c.context === context && c.integration_id === 15368),
      ),
    "Strict Actions checks required",
  );
}

function integer(n) {
  requireThat(Number.isSafeInteger(n) && n > 0, "Invalid event identity");
  return n;
}

export function identify(policy, env, event) {
  const run = event.workflow_run;
  requireThat(
    env.GITHUB_REPOSITORY === policy.repository &&
      event.repository.full_name === policy.repository &&
      event.repository.id === policy.repositoryId &&
      event.repository.private === true &&
      event.repository.owner.id === policy.ownerId &&
      event.repository.fork === false,
    "Repository is outside this private installation",
  );
  requireThat(
    env.GITHUB_EVENT_NAME === "workflow_run" &&
      env.GITHUB_RUN_ATTEMPT === "1" &&
      env.GITHUB_REF === "refs/heads/" + policy.branch &&
      env.GITHUB_WORKFLOW_REF === policy.repository + "/" + controller + "@" + env.GITHUB_REF &&
      oid(env.GITHUB_SHA),
    "Untrusted controller",
  );
  requireThat(
    event.action === "completed" &&
      run.event === "pull_request" &&
      run.path === workflow &&
      run.conclusion === "success" &&
      run.run_attempt === 1 &&
      run.head_repository.id === policy.repositoryId &&
      run.pull_requests.length === 1 &&
      oid(run.head_sha),
    "Untrusted verification request",
  );
  const pr = run.pull_requests[0];
  requireThat(
    pr.head.repo.id === policy.repositoryId &&
      pr.base.repo.id === policy.repositoryId &&
      pr.base.ref === policy.branch &&
      pr.head.sha === run.head_sha &&
      pr.base.sha === env.GITHUB_SHA,
    "Stale or foreign PR",
  );
  const start = Date.parse(run.created_at);
  requireThat(
    Number.isFinite(start) && policy.limit > 0 && policy.limit <= 600,
    "Missing verification time",
  );
  return {
    policy: identity(policy),
    trigger: integer(run.id),
    controller: integer(Number(env.GITHUB_RUN_ID)),
    number: integer(pr.number),
    pr: integer(pr.id),
    base: env.GITHUB_SHA,
    head: run.head_sha,
    start,
    expires: start + policy.limit * 1000,
  };
}

export function budget(ticket, now) {
  const left = ticket.expires - now;
  requireThat(now >= ticket.start && left > 0 && left <= 600000, "Verification deadline elapsed");
  return left;
}

function apiClient(policy, ticket, token) {
  return async (path, body) => {
    const url = "https://api.github.com/repos/" + policy.repository + (path ? "/" + path : "");
    const res = await fetch(url, {
      method: body ? "PUT" : "GET",
      redirect: "error",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
        Accept: "application/vnd.github+json",
      },
      signal: AbortSignal.timeout(Math.min(30000, budget(ticket, Date.now()))),
      body: body ? JSON.stringify(body) : undefined,
    });
    requireThat(res.ok, "GitHub " + path + " returned " + res.status);
    return res.json();
  };
}

export async function revalidate(policy, ticket, api, target) {
  requireThat(ticket.policy === identity(policy) && oid(target), "Changed admission policy or tree");
  const [repo, branch, pr, trigger, current, rules, candidate, jobs] = await Promise.all([
    api(""),
    api("commits/" + policy.branch),
    api("pulls/" + ticket.number),
    api("actions/runs/" + ticket.trigger),
    api("actions/runs/" + ticket.controller),
    api("rules/branches/" + policy.branch),
    api("commits/" + ticket.head),
    api("actions/runs/" + ticket.trigger + "/attempts/1/jobs"),
  ]);
  requireThat(
    candidate.sha === ticket.head && candidate.commit.tree.sha === target,
    "Candidate tree changed",
  );
  requireThat(
    repo.id === policy.repositoryId &&
      repo.owner.id === policy.ownerId &&
      repo.full_name === policy.repository &&
      repo.private === true &&
      repo.fork === false &&
      repo.default_branch === policy.branch &&
      repo.allow_squash_merge === true &&
      branch.sha === ticket.base,
    "Installation or base changed",
  );
  requireThat(
    pr.id === ticket.pr &&
      pr.number === ticket.number &&
      pr.state === "open" &&
      pr.draft === false &&
      pr.base.repo.id === policy.repositoryId &&
      pr.head.repo.id === policy.repositoryId &&
      pr.base.ref === policy.branch &&
      pr.base.sha === ticket.base &&
      pr.head.sha === ticket.head,
    "PR changed or not ready",
  );
  requireThat(
    trigger.id === ticket.trigger &&
      trigger.path === workflow &&
      trigger.run_attempt === 1 &&
      trigger.event === "pull_request" &&
      trigger.head_sha === ticket.head &&
      trigger.status === "completed" &&
      trigger.conclusion === "success" &&
      trigger.head_repository.id === policy.repositoryId &&
      Date.parse(trigger.created_at) === ticket.start &&
      trigger.pull_requests.length === 1 &&
      trigger.pull_requests[0].id === ticket.pr &&
      trigger.pull_requests[0].base.sha === ticket.base &&
      trigger.pull_requests[0].head.sha === ticket.head,
    "Prior check is stale",
  );
  requireThat(
    current.id === ticket.controller &&
      current.path === controller &&
      current.event === "workflow_run" &&
      current.head_sha === ticket.base &&
      current.run_attempt === 1 &&
      current.status === "in_progress",
    "Controller is stale",
  );
  effective(policy, rules);
  requireThat(jobs.total_count === jobs.jobs.length && policy.checks.every((name) => {
    const found = jobs.jobs.filter((j) => j.name === name);
    return found.length === 1 && found[0].run_id === ticket.trigger &&
      found[0].head_sha === ticket.head && found[0].status === "completed" &&
      found[0].conclusion === "success" && found[0].labels.includes(policy.runner);
  }), "Required checks did not run successfully on the reviewed runner");
}

export function decision(ticket, change, files, verification, started, ended) {
  const receipt = {
    ticket, parent: ticket.base, tree: change.target, files, changes: change.changes,
    prior: verification.base, candidate: verification.candidate, proof: verification.proof,
    installation: verification.state.version, worker: verification.state.engine,
    artifacts: identity(verification.receipt), evidence: identity(verification),
    benchmarks: verification.measurements.map(benchmark),
    started, ended,
  };
  return { ...receipt, verification: identity(receipt) };
}

export async function publish(policy, ticket, receipt, api, now = Date.now) {
  const { verification, ...body } = receipt;
  requireThat(
    verification === identity(body) && identity(receipt.ticket) === identity(ticket) &&
      receipt.parent === ticket.base &&
      oid(receipt.tree) &&
      [receipt.evidence, receipt.files, receipt.changes, receipt.prior, receipt.candidate,
        receipt.proof, receipt.installation, receipt.worker, receipt.artifacts].every((value) =>
        typeof value === "string" && /^[a-f0-9]{64}$/.test(value)) &&
      Number.isSafeInteger(receipt.started) && Number.isSafeInteger(receipt.ended) &&
      receipt.started >= ticket.start &&
      receipt.ended >= receipt.started &&
      receipt.ended <= now(),
    "Decision not bound to this attempt",
  );
  budget(ticket, now());
  await revalidate(policy, ticket, api, receipt.tree);
  requireThat(budget(ticket, now()) > 5000, "Insufficient publication time");
  const merged = await api("pulls/" + ticket.number + "/merge", {
    sha: ticket.head,
    merge_method: "squash",
    commit_title: "Admit verified EVOLVE contribution (#" + ticket.number + ")",
    commit_message: message(receipt),
  });
  requireThat(merged.merged && oid(merged.sha), "Merge not confirmed");
  const result = await api("commits/" + merged.sha);
  requireThat(
    result.sha === merged.sha &&
      result.commit.tree.sha === receipt.tree &&
      result.parents.length === 1 &&
      result.parents[0].sha === ticket.base,
    "Merged tree requires review",
  );
  return merged.sha;
}

function output(name, value) {
  appendFileSync(process.env.GITHUB_OUTPUT, name + "=" + value + "\n");
}

async function main() {
  const mode = process.argv[2];
  const policy = JSON.parse(text("framework/ci/policy.json"));
  const env = process.env;
  const event = JSON.parse(text(env.GITHUB_EVENT_PATH));
  const ticket = identify(policy, env, event);
  const api = apiClient(policy, ticket, env.GH_TOKEN);
  const started = Date.now();
  budget(ticket, started);
  requireThat(
    execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim() === ticket.base,
    "Wrong checkout",
  );
  if (mode === "publish") {
    requireThat(enabled(policy, env), "Private publisher not enabled");
    const receipt = JSON.parse(Buffer.from(env.EVOLVE_DECISION, "base64url").toString());
    verifySource(".", ticket, receipt);
    console.log(await publish(policy, ticket, receipt, api));
    return;
  }
  requireThat(["classify", "verify"].includes(mode), "Invalid workflow");
  const change = route(".", ticket.base, ticket.head);
  if (mode === "classify") {
    output("lane", change.lane);
    console.log(change.reason || "New library packages");
    return;
  }
  requireThat(change.lane === "library", "Protected or mixed changes require owner review");
  await revalidate(policy, ticket, api, change.target);
  const receipt = temporary((dir) => {
    const proposal = join(dir, "candidate");
    const files = stage(".", change, proposal);
    const verification = sandbox(proposal, dir, ticket.expires);
    return decision(ticket, change, files, verification, started, Date.now());
  });
  budget(ticket, receipt.ended);
  output("decision", Buffer.from(JSON.stringify(receipt)).toString("base64url"));
  console.log("Verified " + identity(receipt));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
