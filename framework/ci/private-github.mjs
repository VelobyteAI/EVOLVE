import fs from "node:fs";
import path from "node:path";
import {
  checkRemainingSeconds,
  computeOriginAndDeadline,
  createGitHubClient,
  verifyPullRequestIdentity,
} from "./verify-budget.mjs";
import {
  oid,
  parseIsoEpochSeconds,
  positiveInt,
  requireCondition,
} from "./verify-common.mjs";
import { runGit } from "./verify-git.mjs";
import { hex64, isObj } from "./verify-evidence.mjs";
import { MAX_EXPORT_TOTAL_BYTES } from "./verify-evidence-export.mjs";
import {
  assertControllerPrincipal,
  assertNotControllerPrincipal,
  buildPublisherIdentity,
  normalizeArtifactDigest,
} from "./private-receipt.mjs";

function assertCommitMetadataNotController(meta, controller, label) {
  if (!isObj(meta)) {
    return;
  }
  if (meta.name !== undefined) {
    requireCondition(typeof meta.name === "string" && meta.name.trim().length > 0, `Invalid ${label}.name`);
    requireCondition(
      meta.name.trim().toLowerCase() !== controller.login.toLowerCase(),
      `Controller-authored commit metadata rejected (${label}.name)`,
    );
  }
  if (meta.email !== undefined) {
    requireCondition(typeof meta.email === "string" && meta.email.trim().length > 0, `Invalid ${label}.email`);
    const emailLower = meta.email.trim().toLowerCase();
    requireCondition(
      !emailLower.startsWith(`${controller.id}+`) && !emailLower.includes(controller.login.toLowerCase()),
      `Controller-authored commit metadata rejected (${label}.email)`,
    );
  }
}

function assertRunRepoIdentity(repoObj, policy, label) {
  requireCondition(isObj(repoObj), `Missing ${label}`);
  requireCondition(repoObj.id === policy.repository.id, `${label} ID mismatch`);
  if (repoObj.full_name !== undefined) {
    requireCondition(repoObj.full_name === policy.repository.full_name, `${label} full_name mismatch`);
  }
  if (repoObj.private !== undefined) {
    requireCondition(repoObj.private === true, `${label} must be private`);
  }
}

function assertRunActorsNotController(run, controller, label) {
  if (run.actor !== undefined && run.actor !== null) {
    assertNotControllerPrincipal(run.actor, controller, `${label}.actor`);
  }
  if (run.triggering_actor !== undefined && run.triggering_actor !== null) {
    assertNotControllerPrincipal(run.triggering_actor, controller, `${label}.triggering_actor`);
  }
}

export function verifyActorEnv(env = process.env, controller) {
  if (env.GITHUB_ACTOR_ID !== undefined && env.GITHUB_ACTOR_ID !== "") {
    const actorId = positiveInt(env.GITHUB_ACTOR_ID, "GITHUB_ACTOR_ID");
    requireCondition(
      actorId !== controller.id,
      `Controller-triggered execution denied (GITHUB_ACTOR_ID=${actorId})`,
    );
  }
  if (env.GITHUB_ACTOR !== undefined && env.GITHUB_ACTOR !== "") {
    const actorLogin = String(env.GITHUB_ACTOR).trim();
    requireCondition(actorLogin.length > 0, "Invalid GITHUB_ACTOR");
    requireCondition(
      actorLogin.toLowerCase() !== controller.login.toLowerCase(),
      `Controller-triggered execution denied (GITHUB_ACTOR=${actorLogin})`,
    );
  }
}

async function requestGitHubJson({
  method,
  url,
  token,
  body = undefined,
  timeoutMs,
  deadline = null,
  stage,
  fetchImpl,
  nowFn,
  markAmbiguous = false,
}) {
  let effectiveTimeout = timeoutMs;
  if (deadline !== null && deadline !== undefined) {
    const rem = checkRemainingSeconds(deadline, { nowEpoch: nowFn(), minSeconds: 1, stage });
    effectiveTimeout = Math.min(timeoutMs, rem * 1000);
  }
  const controller = new AbortController();
  let timerId;
  const timeoutPromise = new Promise((_, reject) => {
    timerId = setTimeout(() => {
      controller.abort();
      const err = new Error(`GitHub API ${method} ${stage} timed out after ${effectiveTimeout}ms`);
      if (markAmbiguous) err.ambiguous = true;
      reject(err);
    }, effectiveTimeout);
  });
  const doFetch = async () => {
    let response;
    try {
      response = await fetchImpl(url, {
        method,
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${token}`,
          ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "EVOLVE-private-admission",
        },
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        redirect: "error",
        signal: controller.signal,
      });
    } catch (fetchErr) {
      const err = new Error(`GitHub API ${method} ${stage} transport error: ${fetchErr?.message || fetchErr}`);
      if (markAmbiguous) err.ambiguous = true;
      throw err;
    }
    const text = await response.text();
    if (!response.ok) {
      const err = new Error(`GitHub API ${method} ${stage} failed (${response.status}): ${text.slice(0, 500)}`);
      err.status = response.status;
      if (markAmbiguous) err.ambiguous = response.status >= 500;
      throw err;
    }
    try {
      return JSON.parse(text);
    } catch (parseErr) {
      const err = new Error(`GitHub API ${method} ${stage} returned invalid JSON: ${parseErr?.message || parseErr}`);
      if (markAmbiguous) err.ambiguous = true;
      throw err;
    }
  };
  const fetchPromise = doFetch();
  fetchPromise.catch(() => {});
  let data;
  try {
    data = await Promise.race([fetchPromise, timeoutPromise]);
  } finally {
    clearTimeout(timerId);
  }
  if (deadline !== null && deadline !== undefined) {
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), minSeconds: 1, stage: `post ${stage}` });
  }
  return data;
}

function validateApiBase(apiBase, allowCustomBase) {
  const cleanBase = apiBase.replace(/\/+$/, "");
  if (!allowCustomBase) {
    requireCondition(cleanBase === "https://api.github.com", "Unexpected GitHub API base");
  }
  return cleanBase;
}

export async function fetchGitHubRepo({
  token,
  repo,
  apiBase = "https://api.github.com",
  fetchImpl = globalThis.fetch,
  allowCustomBase = false,
  requestTimeoutMs = 15000,
  deadline = null,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  requireCondition(typeof token === "string" && token.length > 0, "Missing GH_TOKEN");
  requireCondition(typeof repo === "string" && /^[^/]+\/[^/]+$/.test(repo), "Invalid repository name");
  const cleanBase = validateApiBase(apiBase, allowCustomBase);
  requireCondition(typeof fetchImpl === "function", "Missing fetch implementation");
  return requestGitHubJson({
    method: "GET",
    url: `${cleanBase}/repos/${repo}`,
    token,
    timeoutMs: positiveInt(requestTimeoutMs, "requestTimeoutMs"),
    deadline,
    stage: "GitHub API GET repo",
    fetchImpl,
    nowFn,
  });
}

export async function verifyPinnedRepository({
  env = process.env,
  policy,
  repoFetch = null,
  fetchImpl = globalThis.fetch,
  apiBase = "https://api.github.com",
  allowCustomBase = false,
  deadline = null,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  const envRepoId = positiveInt(env.GITHUB_REPOSITORY_ID, "GITHUB_REPOSITORY_ID");
  requireCondition(
    envRepoId === policy.repository.id,
    `Denied repository ID ${envRepoId}; expected ${policy.repository.id}`,
  );
  requireCondition(
    env.GITHUB_REPOSITORY === policy.repository.full_name,
    `Denied repository ${env.GITHUB_REPOSITORY}; expected ${policy.repository.full_name}`,
  );
  const repoData = repoFetch
    ? await repoFetch({ deadline })
    : await fetchGitHubRepo({
        token: env.GH_TOKEN,
        repo: policy.repository.full_name,
        apiBase,
        fetchImpl,
        allowCustomBase,
        deadline,
        nowFn,
      });
  requireCondition(isObj(repoData), "Missing GitHub repository metadata");
  requireCondition(repoData.id === policy.repository.id, `Pinned repository ID mismatch: ${repoData.id}`);
  requireCondition(
    repoData.full_name === policy.repository.full_name,
    `Pinned repository full_name mismatch: ${repoData.full_name}`,
  );
  requireCondition(
    isObj(repoData.owner) && repoData.owner.id === policy.repository.owner_id,
    "Pinned repository owner ID mismatch",
  );
  requireCondition(repoData.private === true, "Denied non-private repository");
  requireCondition(
    repoData.visibility === policy.repository.visibility,
    `Denied repository visibility '${repoData.visibility}'; expected '${policy.repository.visibility}'`,
  );
  requireCondition(
    repoData.default_branch === policy.controls.protected_branch,
    `Default branch '${repoData.default_branch}' does not match '${policy.controls.protected_branch}'`,
  );
  requireCondition(repoData.allow_squash_merge === true, "Repository must allow squash merge");
  requireCondition(repoData.allow_merge_commit === false, "Repository must disable merge commits");
  requireCondition(repoData.allow_rebase_merge === false, "Repository must disable rebase merge");
  requireCondition(repoData.allow_auto_merge === false, "Repository must disable auto-merge");
  return repoData;
}

export function createPinnedApiClient({
  env = process.env,
  policy,
  apiBase = "https://api.github.com",
  fetchImpl = globalThis.fetch,
  allowCustomBase = false,
  requestTimeoutMs = 15000,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  const repo = policy.repository.full_name;
  requireCondition(env.GITHUB_REPOSITORY === repo, `Denied repository ${env.GITHUB_REPOSITORY}; expected ${repo}`);
  const token = env.GH_TOKEN;
  requireCondition(typeof token === "string" && token.length > 0, "Missing GH_TOKEN");
  const cleanBase = validateApiBase(apiBase, allowCustomBase);
  requireCondition(typeof fetchImpl === "function", "Missing fetch implementation");
  const maxReqMs = positiveInt(requestTimeoutMs, "requestTimeoutMs");

  const baseClient = createGitHubClient({
    token,
    repo,
    apiBase,
    fetchImpl,
    allowCustomBase,
    requestTimeoutMs: maxReqMs,
    nowFn,
  });

  async function put(resourcePath, body, { deadline = null } = {}) {
    const cleanPath = resourcePath.replace(/^\/+/, "");
    return requestGitHubJson({
      method: "PUT",
      url: `${cleanBase}/repos/${repo}/${cleanPath}`,
      token,
      body,
      timeoutMs: maxReqMs,
      deadline,
      stage: `GitHub API PUT ${cleanPath}`,
      fetchImpl,
      nowFn,
      markAmbiguous: true,
    });
  }

  return { get: baseClient.get, put };
}

export async function verifyEffectiveMainRules({ api, policy, deadline = null }) {
  const branch = policy.controls.protected_branch;
  const rulesetId = positiveInt(policy.controls.ruleset_id, "controls.ruleset_id");
  let rules;
  try {
    rules = await api.get(`rules/branches/${branch}`, { deadline });
  } catch (err) {
    throw new Error(`Effective main rules check failed (${err?.message || err}); requires rules/branches/${branch}`);
  }
  requireCondition(Array.isArray(rules) && rules.length > 0, `Missing effective branch rules for '${branch}'`);

  const pinnedRules = rules.filter((r) => isObj(r) && r.ruleset_id === rulesetId);
  for (const requiredType of ["deletion", "non_fast_forward", "required_linear_history"]) {
    requireCondition(
      pinnedRules.some((r) => r.type === requiredType),
      `Effective '${branch}' rules missing '${requiredType}' from ruleset ${rulesetId}`,
    );
  }

  const prRules = pinnedRules.filter((r) => r.type === "pull_request");
  requireCondition(prRules.length >= 1, `Effective '${branch}' rules missing 'pull_request' from ruleset ${rulesetId}`);
  for (const rule of rules.filter((r) => isObj(r) && r.type === "pull_request")) {
    const p = rule.parameters;
    requireCondition(isObj(p), `Effective '${branch}' pull_request rule missing parameters`);
    requireCondition(
      Array.isArray(p.allowed_merge_methods) &&
        p.allowed_merge_methods.length === 1 &&
        p.allowed_merge_methods[0] === policy.controls.allowed_merge_method,
      `Effective '${branch}' rules must restrict allowed_merge_methods to ['${policy.controls.allowed_merge_method}']`,
    );
    requireCondition(p.dismiss_stale_reviews_on_push === true, `Effective '${branch}' rules must dismiss stale reviews on push`);
    requireCondition(p.require_code_owner_review === true, `Effective '${branch}' rules must require CODEOWNERS review`);
    requireCondition(
      p.require_extra_approval_for_unattributed_changes === true,
      `Effective '${branch}' rules must require extra approval for unattributed changes`,
    );
    requireCondition(p.required_review_thread_resolution === true, `Effective '${branch}' rules must require review thread resolution`);
    requireCondition(
      Number.isSafeInteger(p.required_approving_review_count) && p.required_approving_review_count >= 0,
      `Effective '${branch}' rules invalid required_approving_review_count`,
    );
    if (isObj(p.dismissal_restriction) && p.dismissal_restriction.enabled === true) {
      requireCondition(
        Array.isArray(p.dismissal_restriction.allowed_actors) && p.dismissal_restriction.allowed_actors.length === 0,
        `Effective '${branch}' rules must not allow dismissal actors`,
      );
    }
  }

  const checkRules = pinnedRules.filter((r) => r.type === "required_status_checks");
  requireCondition(
    checkRules.length >= 1,
    `Effective '${branch}' rules missing 'required_status_checks' from ruleset ${rulesetId}`,
  );
  const hasSatisfiedChecks = checkRules.some((rule) => {
    const p = rule.parameters;
    if (!isObj(p) || p.do_not_enforce_on_create !== false || p.strict_required_status_checks_policy !== true) {
      return false;
    }
    if (!Array.isArray(p.required_status_checks)) return false;
    return policy.controls.required_status_checks.every((reqCheck) =>
      p.required_status_checks.some(
        (c) => isObj(c) && c.context === reqCheck.context && c.integration_id === reqCheck.integration_id,
      ),
    );
  });
  requireCondition(
    hasSatisfiedChecks,
    `Effective '${branch}' rules missing strict required status checks (report, framework) from integration 15368`,
  );

  return { rulesetId, ruleCount: rules.length };
}

export function verifyOperatorSetup({ policy, env = process.env }) {
  const optInVar = policy.publication.opt_in_env_var;
  requireCondition(
    env[optInVar] === "1",
    `Missing explicit operator opt-in environment variable ${optInVar}=1`,
  );
  const noBypassVar = policy.publication.no_bypass_attestation_env_var;
  requireCondition(
    env[noBypassVar] === "1",
    `Missing operator no-bypass setup attestation environment variable ${noBypassVar}=1`,
  );
  return { optInVar, noBypassVar };
}

export async function fetchAndVerifyPublisherRunAttempt({ api, policy, runId, runAttempt, expectedHeadSha, deadline = null }) {
  const validRunId = positiveInt(runId, "publisher run_id");
  const validAttempt = positiveInt(runAttempt, "publisher run_attempt");
  const run = await api.get(`actions/runs/${validRunId}/attempts/${validAttempt}`, { deadline });
  requireCondition(isObj(run), `Missing workflow run ${validRunId} attempt ${validAttempt}`);
  requireCondition(run.id === validRunId, "Publisher workflow run ID mismatch");
  requireCondition(
    positiveInt(run.run_attempt, "publisher run.run_attempt") === validAttempt,
    "Publisher workflow run attempt mismatch",
  );
  assertRunRepoIdentity(run.repository, policy, "Publisher workflow run repository");
  if (run.head_repository !== undefined) {
    assertRunRepoIdentity(run.head_repository, policy, "Publisher workflow run head_repository");
  }
  requireCondition(
    run.event === "workflow_run",
    `Private admission requires trusted workflow_run event, got '${run.event}'`,
  );
  requireCondition(
    run.head_branch === policy.controls.protected_branch,
    `Private admission workflow_run must run from '${policy.controls.protected_branch}', got '${run.head_branch}'`,
  );
  requireCondition(
    run.path === policy.controls.publisher_workflow_path,
    `Unexpected publisher workflow path '${run.path ?? ""}'`,
  );
  requireCondition(
    oid(run.head_sha, "publisher run.head_sha") === oid(expectedHeadSha, "expectedHeadSha"),
    "Publisher workflow run head_sha mismatch",
  );
  parseIsoEpochSeconds(run.created_at, "publisher workflow run created_at");
  assertRunActorsNotController(run, policy.controller, "publisher run");
  return run;
}

export async function verifyCurrentWorkflowRun({
  api,
  policy,
  repoDir,
  env = process.env,
  runCmd,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  const currentRunId = positiveInt(env.GITHUB_RUN_ID, "GITHUB_RUN_ID");
  const currentRunAttempt = positiveInt(env.GITHUB_RUN_ATTEMPT, "GITHUB_RUN_ATTEMPT");
  const workspaceHead = oid(
    runGit(repoDir, ["rev-parse", "HEAD"], runCmd, { deadline: null, timeoutMs: 15000, nowFn }).trim(),
    "workspace HEAD",
  );
  const currentRun = await fetchAndVerifyPublisherRunAttempt({
    api,
    policy,
    runId: currentRunId,
    runAttempt: currentRunAttempt,
    expectedHeadSha: workspaceHead,
  });
  const currentCreatedAt = parseIsoEpochSeconds(currentRun.created_at, "current workflow run created_at");
  const outerDeadline = currentCreatedAt + policy.budget_seconds;
  const publisher = buildPublisherIdentity({
    policy,
    runId: currentRunId,
    runAttempt: currentRunAttempt,
    headSha: workspaceHead,
  });
  return { currentRun, currentRunId, currentRunAttempt, currentCreatedAt, outerDeadline, workspaceHead, publisher };
}

function readEventPayloadFile(eventPath) {
  requireCondition(!/[\0\r\n]/.test(eventPath) && path.isAbsolute(eventPath), "Invalid GITHUB_EVENT_PATH");
  const dir = path.dirname(eventPath);
  const dirStat = fs.lstatSync(dir);
  requireCondition(!dirStat.isSymbolicLink() && dirStat.isDirectory(), "Invalid GITHUB_EVENT_PATH directory");
  const fileStat = fs.lstatSync(eventPath);
  requireCondition(!fileStat.isSymbolicLink() && fileStat.isFile(), "Invalid GITHUB_EVENT_PATH file");
  const raw = fs.readFileSync(eventPath);
  requireCondition(raw.length > 0, "Empty GITHUB_EVENT_PATH");
  const parsed = JSON.parse(raw.toString("utf8"));
  requireCondition(isObj(parsed), "Invalid GITHUB_EVENT_PATH JSON object");
  return parsed;
}

export function readTriggerEventBinding({ policy, env = process.env }) {
  const triggerRunId = positiveInt(env.TRIGGER_RUN_ID, "TRIGGER_RUN_ID");
  const triggerRunAttempt = positiveInt(env.TRIGGER_RUN_ATTEMPT, "TRIGGER_RUN_ATTEMPT");
  const triggerEvent = env.TRIGGER_EVENT;
  requireCondition(typeof triggerEvent === "string" && triggerEvent.length > 0, "Missing TRIGGER_EVENT");

  let binding;
  if (triggerEvent !== "pull_request") {
    binding = {
      isPullRequest: false,
      triggerRunId,
      triggerRunAttempt,
      triggerEvent,
      triggerHeadSha: env.TRIGGER_HEAD_SHA ? oid(env.TRIGGER_HEAD_SHA, "TRIGGER_HEAD_SHA") : null,
    };
  } else {
    const triggerWorkflowPath = env.TRIGGER_WORKFLOW_PATH;
    requireCondition(
      triggerWorkflowPath === policy.controls.trigger_workflow_path,
      `Unexpected event trigger workflow path '${triggerWorkflowPath ?? ""}'`,
    );
    requireCondition(
      env.TRIGGER_CONCLUSION === "success",
      `Unsupported event trigger conclusion '${env.TRIGGER_CONCLUSION ?? ""}'`,
    );
    const triggerHeadSha = oid(env.TRIGGER_HEAD_SHA, "TRIGGER_HEAD_SHA");
    const triggerHeadRepoId = positiveInt(env.TRIGGER_HEAD_REPO_ID, "TRIGGER_HEAD_REPO_ID");
    requireCondition(
      triggerHeadRepoId === policy.repository.id,
      `Event trigger head repository ID ${triggerHeadRepoId} mismatch`,
    );
    const prNumber = positiveInt(env.EVENT_PR_NUMBER, "EVENT_PR_NUMBER");
    const prId = positiveInt(env.EVENT_PR_ID, "EVENT_PR_ID");
    const prHeadSha = oid(env.EVENT_PR_HEAD_SHA, "EVENT_PR_HEAD_SHA");
    requireCondition(prHeadSha === triggerHeadSha, "Event PR head SHA does not match trigger workflow_run head_sha");
    const prHeadRepoId = positiveInt(env.EVENT_PR_HEAD_REPO_ID, "EVENT_PR_HEAD_REPO_ID");
    requireCondition(prHeadRepoId === policy.repository.id, "Event PR head repository ID mismatch");
    const prBaseRepoId = positiveInt(env.EVENT_PR_BASE_REPO_ID, "EVENT_PR_BASE_REPO_ID");
    requireCondition(prBaseRepoId === policy.repository.id, "Event PR base repository ID mismatch");
    requireCondition(
      env.EVENT_PR_BASE_REF === policy.controls.protected_branch,
      `Event PR base ref '${env.EVENT_PR_BASE_REF ?? ""}' must be '${policy.controls.protected_branch}'`,
    );
    binding = {
      isPullRequest: true,
      triggerRunId,
      triggerRunAttempt,
      triggerEvent,
      triggerWorkflowPath,
      triggerHeadSha,
      triggerHeadRepoId,
      prNumber,
      prId,
      prHeadSha,
      prHeadRepoId,
      prBaseRepoId,
      prBaseRef: env.EVENT_PR_BASE_REF,
    };
  }

  if (typeof env.GITHUB_EVENT_PATH === "string" && env.GITHUB_EVENT_PATH.length > 0) {
    const payload = readEventPayloadFile(env.GITHUB_EVENT_PATH);
    assertRunRepoIdentity(payload.repository, policy, "Event repository");
    const wr = payload.workflow_run;
    requireCondition(isObj(wr), "Missing workflow_run in event payload");
    requireCondition(positiveInt(wr.id, "event.workflow_run.id") === triggerRunId, "Event workflow_run.id mismatch");
    requireCondition(
      positiveInt(wr.run_attempt, "event.workflow_run.run_attempt") === triggerRunAttempt,
      "Event workflow_run.run_attempt mismatch",
    );
    requireCondition(wr.event === triggerEvent, "Event workflow_run.event mismatch");
    assertRunActorsNotController(wr, policy.controller, "event.workflow_run");
    if (binding.isPullRequest) {
      requireCondition(wr.path === binding.triggerWorkflowPath, "Event workflow_run.path mismatch");
      requireCondition(wr.conclusion === "success", "Event workflow_run.conclusion mismatch");
      requireCondition(oid(wr.head_sha, "event.workflow_run.head_sha") === binding.triggerHeadSha, "Event workflow_run.head_sha mismatch");
      assertRunRepoIdentity(wr.head_repository, policy, "Event workflow_run.head_repository");
      requireCondition(
        Array.isArray(wr.pull_requests) && wr.pull_requests.length === 1,
        "Event workflow_run.pull_requests must contain exactly 1 PR",
      );
      const epr = wr.pull_requests[0];
      requireCondition(isObj(epr), "Invalid event workflow_run.pull_requests[0]");
      requireCondition(positiveInt(epr.number, "event PR number") === binding.prNumber, "Event PR number mismatch");
      requireCondition(positiveInt(epr.id, "event PR id") === binding.prId, "Event PR id mismatch");
      requireCondition(oid(epr.head?.sha, "event PR head.sha") === binding.prHeadSha, "Event PR head.sha mismatch");
      requireCondition(
        positiveInt(epr.head?.repo?.id, "event PR head.repo.id") === binding.prHeadRepoId,
        "Event PR head.repo.id mismatch",
      );
      requireCondition(
        positiveInt(epr.base?.repo?.id, "event PR base.repo.id") === binding.prBaseRepoId,
        "Event PR base.repo.id mismatch",
      );
      requireCondition(epr.base?.ref === binding.prBaseRef, "Event PR base.ref mismatch");
    }
  }

  return binding;
}

export async function fetchAndVerifyTriggerRunAttempt({
  api,
  policy,
  triggerRunId,
  triggerRunAttempt,
  deadline = null,
  rejectNonPr = false,
  expectedHeadSha = null,
  prNumber = null,
  prId = null,
  eventBinding = null,
}) {
  const validRunId = positiveInt(triggerRunId, "TRIGGER_RUN_ID");
  const validAttempt = positiveInt(triggerRunAttempt, "TRIGGER_RUN_ATTEMPT");
  const triggerRun = await api.get(`actions/runs/${validRunId}/attempts/${validAttempt}`, { deadline });
  requireCondition(isObj(triggerRun), `Missing trigger workflow run ${validRunId} attempt ${validAttempt}`);
  requireCondition(triggerRun.id === validRunId, "Trigger workflow run ID mismatch");
  requireCondition(
    positiveInt(triggerRun.run_attempt, "triggerRun.run_attempt") === validAttempt,
    "Trigger workflow run attempt mismatch",
  );
  assertRunRepoIdentity(triggerRun.repository, policy, "Trigger workflow run repository");
  assertRunActorsNotController(triggerRun, policy.controller, "triggerRun");
  if (eventBinding) {
    requireCondition(triggerRun.event === eventBinding.triggerEvent, "Fetched trigger run event mismatch against event");
  }
  if (triggerRun.event !== "pull_request") {
    if (triggerRun.head_repository !== undefined) {
      assertRunRepoIdentity(triggerRun.head_repository, policy, "Trigger workflow run head_repository (forks denied)");
    }
    if (rejectNonPr) {
      throw new Error(`Unsupported trigger event for private publication: ${triggerRun.event}`);
    }
    return { isPullRequest: false, triggerRunId: validRunId, triggerRunAttempt: validAttempt, triggerRun };
  }
  assertRunRepoIdentity(triggerRun.head_repository, policy, "Trigger workflow run head_repository (forks denied)");
  requireCondition(
    triggerRun.path === policy.controls.trigger_workflow_path,
    `Unexpected trigger workflow path '${triggerRun.path ?? ""}'`,
  );
  requireCondition(
    triggerRun.status === "completed" && triggerRun.conclusion === "success",
    `Trigger workflow run ${validRunId} attempt ${validAttempt} is not a completed success (${triggerRun.status}/${triggerRun.conclusion})`,
  );
  const triggerCreatedAt = parseIsoEpochSeconds(triggerRun.created_at, "trigger workflow run created_at");
  const headSha = oid(triggerRun.head_sha, "triggerRun head_sha");
  if (expectedHeadSha !== null && expectedHeadSha !== undefined) {
    requireCondition(headSha === oid(expectedHeadSha, "expectedHeadSha"), "Trigger workflow run head SHA mismatch");
  }
  if (eventBinding) {
    requireCondition(eventBinding.isPullRequest === true, "Trigger event binding mismatch");
    requireCondition(headSha === eventBinding.triggerHeadSha, "Trigger workflow run head_sha mismatch against event");
  }
  requireCondition(
    Array.isArray(triggerRun.pull_requests) && triggerRun.pull_requests.length === 1,
    `Trigger workflow run ${validRunId} attempt ${validAttempt} must have exactly 1 associated pull request`,
  );
  const assocPr = triggerRun.pull_requests[0];
  requireCondition(isObj(assocPr), "Invalid associated pull request on trigger workflow run");
  const assocPrNumber = positiveInt(assocPr.number, "triggerRun.pull_requests[0].number");
  const assocPrId = positiveInt(assocPr.id, "triggerRun.pull_requests[0].id");
  requireCondition(
    assocPr.base?.repo?.id === policy.repository.id,
    "Trigger workflow run PR base repository mismatch",
  );
  requireCondition(
    assocPr.head?.repo?.id === policy.repository.id,
    "Trigger workflow run PR head repository mismatch",
  );
  requireCondition(
    assocPr.base?.ref === policy.controls.protected_branch,
    `Trigger workflow run PR base ref '${assocPr.base?.ref ?? ""}' must be '${policy.controls.protected_branch}'`,
  );
  requireCondition(
    oid(assocPr.head?.sha, "triggerRun.pull_requests[0].head.sha") === headSha,
    "Trigger workflow run PR head SHA mismatch",
  );
  if (assocPr.user !== undefined && assocPr.user !== null) {
    assertNotControllerPrincipal(assocPr.user, policy.controller, "associated pull_request.user");
  }
  if (eventBinding) {
    requireCondition(
      assocPrNumber === eventBinding.prNumber &&
        assocPrId === eventBinding.prId &&
        assocPr.head.sha === eventBinding.prHeadSha &&
        assocPr.head.repo.id === eventBinding.prHeadRepoId &&
        assocPr.base.repo.id === eventBinding.prBaseRepoId &&
        assocPr.base.ref === eventBinding.prBaseRef,
      "Fetched trigger run PR association mismatch against event",
    );
  }
  if (prNumber !== null) {
    requireCondition(
      assocPrNumber === prNumber && (prId === null || assocPrId === prId),
      "Trigger workflow run PR association mismatch",
    );
  }
  return {
    isPullRequest: true,
    triggerRunId: validRunId,
    triggerRunAttempt: validAttempt,
    headSha,
    prNumber: assocPrNumber,
    prId: assocPrId,
    triggerCreatedAt,
    triggerRun,
    eventBinding,
  };
}

export async function verifyTriggerWorkflowRun({
  api,
  policy,
  env = process.env,
  deadline = null,
  rejectNonPr = false,
}) {
  const eventBinding = readTriggerEventBinding({ policy, env });
  if (rejectNonPr && !eventBinding.isPullRequest) {
    throw new Error(`Unsupported trigger event for private publication: ${eventBinding.triggerEvent}`);
  }
  return fetchAndVerifyTriggerRunAttempt({
    api,
    policy,
    triggerRunId: eventBinding.triggerRunId,
    triggerRunAttempt: eventBinding.triggerRunAttempt,
    deadline,
    rejectNonPr,
    eventBinding,
  });
}

export function verifyTriggerEpoch({ policy, epochStartedAt, triggerCreatedAt, origin }) {
  if (!policy.publication.enabled) {
    return;
  }
  requireCondition(
    Number.isSafeInteger(epochStartedAt) && epochStartedAt > 0,
    "Active publication policy missing valid epoch_started_at",
  );
  requireCondition(
    triggerCreatedAt >= epochStartedAt,
    `Trigger workflow run (${triggerCreatedAt}) precedes reviewed opt-in epoch (${epochStartedAt})`,
  );
  requireCondition(
    origin >= epochStartedAt,
    `Trusted workflow origin (${origin}) precedes reviewed opt-in epoch (${epochStartedAt})`,
  );
}

export const RECOVERY_GET_BUDGET_SECONDS = 60;

export function createRecoveryGetDeadline(nowFn = () => Math.floor(Date.now() / 1000)) {
  return positiveInt(nowFn(), "nowEpoch") + RECOVERY_GET_BUDGET_SECONDS;
}

export function createReadOnlyRecoveryApi(api, recoveryDeadline) {
  requireCondition(api && typeof api.get === "function", "Missing API get method");
  const boundDeadline = positiveInt(recoveryDeadline, "recoveryDeadline");
  return {
    get(resourcePath) {
      return api.get(resourcePath, { deadline: boundDeadline });
    },
  };
}

export async function computeTrustedOrigin({
  api,
  policy,
  headSha,
  triggerRun,
  prNumber,
  prId,
  outerDeadline = null,
  nowFn = () => Math.floor(Date.now() / 1000),
  enforceBudget = true,
  recoveryDeadline = null,
  maxPages = 10,
}) {
  const validHeadSha = oid(headSha, "headSha");
  const validPrNumber = positiveInt(prNumber, "prNumber");
  const validPrId = positiveInt(prId, "prId");
  const triggerRunId = positiveInt(triggerRun?.id, "triggerRun.id");
  const triggerCreatedAt = parseIsoEpochSeconds(triggerRun?.created_at, "trigger workflow run created_at");
  const transportApi = enforceBudget
    ? api
    : createReadOnlyRecoveryApi(api, recoveryDeadline ?? createRecoveryGetDeadline(nowFn));
  const budget = await computeOriginAndDeadline({
    api: transportApi,
    repoId: policy.repository.id,
    headSha: validHeadSha,
    currentRunId: triggerRunId,
    eventName: "pull_request",
    prNumber: validPrNumber,
    prId: validPrId,
    ...(enforceBudget
      ? { nowFn, outerDeadline }
      : { nowEpoch: triggerCreatedAt, outerDeadline: null }),
    maxPages,
  });
  if (enforceBudget) {
    return budget;
  }
  return {
    origin: budget.origin,
    deadline: budget.deadline,
    remaining: budget.deadline - nowFn(),
  };
}

export function verifyMergingPrincipal(pr, policy) {
  requireCondition(isObj(pr), "Missing pull request metadata");
  const mergedBy = assertControllerPrincipal(pr.merged_by, policy.controller, "PR merged_by");
  const author = assertNotControllerPrincipal(pr.user, policy.controller, "pr.user");
  requireCondition(
    mergedBy.id !== author.id && mergedBy.login.toLowerCase() !== author.login.toLowerCase(),
    "Controller cannot merge its own pull request",
  );
  return mergedBy;
}

function assertPrivateRepoDescriptor(repo, policy, label) {
  requireCondition(
    isObj(repo) &&
      repo.id === policy.repository.id &&
      repo.full_name === policy.repository.full_name &&
      repo.private === true &&
      repo.visibility === policy.repository.visibility,
    `${label} does not match pinned private repository`,
  );
}

export async function verifyPrivatePullRequest({
  api,
  policy,
  prNumber,
  prId = null,
  prHead,
  expectedBase = null,
  allowMerged = false,
  requireClean = true,
  deadline = null,
}) {
  const pr = await verifyPullRequestIdentity({
    api,
    repoId: policy.repository.id,
    prNumber,
    prId,
    prHead,
    deadline,
  });
  assertNotControllerPrincipal(pr.user, policy.controller, "pr.user");
  requireCondition(
    pr.base?.ref === policy.controls.protected_branch,
    `Pull request base branch '${pr.base?.ref}' must be '${policy.controls.protected_branch}'`,
  );
  assertPrivateRepoDescriptor(pr.base?.repo, policy, "Pull request base repository");
  assertPrivateRepoDescriptor(pr.head?.repo, policy, "Pull request head repository (forks denied)");

  const baseSha = oid(pr.base?.sha, "PR base SHA");
  const headSha = oid(pr.head?.sha, "PR head SHA");

  requireCondition(typeof pr.merged === "boolean", `Pull request #${pr.number} missing boolean merged state`);
  if (allowMerged && pr.merged === true) {
    const branch = await api.get(`branches/${policy.controls.protected_branch}`, { deadline });
    requireCondition(isObj(branch) && isObj(branch.commit), `Missing protected branch '${policy.controls.protected_branch}'`);
    const branchTip = oid(branch.commit.sha, "protected branch tip SHA");
    requireCondition(pr.state === "closed", `Merged pull request #${pr.number} must be closed (${pr.state})`);
    const mergeSha = oid(pr.merge_commit_sha, "PR merge_commit_sha");
    verifyMergingPrincipal(pr, policy);
    return { pr, baseSha, headSha, mergeSha, branchTip, alreadyMerged: true };
  }

  requireCondition(pr.state === "open", `Pull request #${pr.number} is not open (${pr.state})`);
  requireCondition(pr.merged === false, `Pull request #${pr.number} is already merged`);
  if (!requireClean) {
    return { pr, baseSha, headSha, mergeSha: pr.merge_commit_sha ?? null, branchTip: null, alreadyMerged: false };
  }

  const branch = await api.get(`branches/${policy.controls.protected_branch}`, { deadline });
  requireCondition(isObj(branch) && isObj(branch.commit), `Missing protected branch '${policy.controls.protected_branch}'`);
  const branchTip = oid(branch.commit.sha, "protected branch tip SHA");

  requireCondition(pr.draft === false, `Pull request #${pr.number} is a draft`);
  requireCondition(pr.mergeable === true, `Pull request #${pr.number} is not mergeable`);
  requireCondition(
    pr.mergeable_state === "clean",
    `Pull request #${pr.number} mergeable_state '${pr.mergeable_state}' is not clean`,
  );
  if (expectedBase !== null && expectedBase !== undefined) {
    requireCondition(baseSha === oid(expectedBase, "expectedBase"), "Pull request base SHA moved; refresh required");
  }
  requireCondition(branchTip === baseSha, "Pull request base SHA is stale relative to protected branch tip");
  const mergeSha = oid(pr.merge_commit_sha, "PR merge_commit_sha");
  return { pr, baseSha, headSha, mergeSha, branchTip, alreadyMerged: false };
}

function verifyCommitPrincipalNotController(commitObj, policy, label) {
  for (const field of ["author", "committer"]) {
    if (commitObj[field] !== undefined && commitObj[field] !== null) {
      assertNotControllerPrincipal(commitObj[field], policy.controller, `${label}.${field}`);
    }
    if (commitObj.commit?.[field] !== undefined && commitObj[field] !== null) {
      assertCommitMetadataNotController(commitObj.commit[field], policy.controller, `${label}.commit.${field}`);
    }
  }
}


export async function verifyEvidenceArtifact({
  api,
  policy,
  artifactId,
  artifactName,
  artifactDigest,
  expectedRunId,
  expectedHeadSha,
  deadline = null,
}) {
  const validId = positiveInt(artifactId, "evidence artifact ID");
  requireCondition(
    typeof artifactName === "string" &&
      /^evolve-private-evidence-[1-9][0-9]*-[1-9][0-9]*-[0-9a-f]{16}$/.test(artifactName),
    "Invalid evidence artifact name",
  );
  const expectedDigestSha256 = normalizeArtifactDigest(artifactDigest, "evidence artifact digest");
  const validRunId = positiveInt(expectedRunId, "expectedRunId");
  const validHead = oid(expectedHeadSha, "expectedHeadSha");

  const artifact = await api.get(`actions/artifacts/${validId}`, { deadline });
  requireCondition(isObj(artifact), `Missing evidence artifact ${validId}`);
  requireCondition(positiveInt(artifact.id, "artifact.id") === validId, "Evidence artifact ID mismatch");
  requireCondition(artifact.name === artifactName, "Evidence artifact name mismatch");
  requireCondition(artifact.expired === false, "Evidence artifact is expired");
  const sizeBytes = positiveInt(artifact.size_in_bytes, "artifact.size_in_bytes");
  requireCondition(sizeBytes <= MAX_EXPORT_TOTAL_BYTES, "Evidence artifact exceeds size limit");
  requireCondition(
    normalizeArtifactDigest(artifact.digest, "artifact.digest") === expectedDigestSha256,
    "Evidence artifact digest mismatch",
  );
  const createdAt = parseIsoEpochSeconds(artifact.created_at, "artifact.created_at");
  const expiresAt = parseIsoEpochSeconds(artifact.expires_at, "artifact.expires_at");
  requireCondition(
    expiresAt > createdAt && expiresAt - createdAt <= 2 * 86400,
    "Evidence artifact retention exceeds short-lived limit",
  );
  const wfRun = artifact.workflow_run;
  requireCondition(isObj(wfRun), "Evidence artifact missing workflow_run metadata");
  requireCondition(
    positiveInt(wfRun.id, "artifact.workflow_run.id") === validRunId,
    "Evidence artifact workflow_run.id mismatch",
  );
  requireCondition(
    positiveInt(wfRun.repository_id, "artifact.workflow_run.repository_id") === policy.repository.id,
    "Evidence artifact workflow_run.repository_id mismatch",
  );
  requireCondition(
    positiveInt(wfRun.head_repository_id, "artifact.workflow_run.head_repository_id") === policy.repository.id,
    "Evidence artifact workflow_run.head_repository_id mismatch",
  );
  requireCondition(
    wfRun.head_branch === policy.controls.protected_branch,
    "Evidence artifact workflow_run.head_branch mismatch",
  );
  requireCondition(
    oid(wfRun.head_sha, "artifact.workflow_run.head_sha") === validHead,
    "Evidence artifact workflow_run.head_sha mismatch",
  );
  return {
    id: validId,
    name: artifactName,
    digest_sha256: expectedDigestSha256,
  };
}

export async function verifyExactOneParentHead({ api, policy, pr, baseSha, headSha, headTree = null, deadline = null }) {
  requireCondition(pr.commits === 1, `Pull request #${pr.number} must contain exactly 1 commit, found ${pr.commits}`);
  const headCommit = await api.get(`commits/${headSha}`, { deadline });
  requireCondition(isObj(headCommit), `Missing head commit ${headSha}`);
  requireCondition(oid(headCommit.sha, "head commit SHA") === headSha, "Head commit SHA mismatch");
  requireCondition(
    Array.isArray(headCommit.parents) &&
      headCommit.parents.length === 1 &&
      oid(headCommit.parents[0]?.sha, "head commit parent SHA") === baseSha,
    `Pull request head ${headSha} must be a single-parent commit directly on base ${baseSha}`,
  );
  const resolvedHeadTree = oid(headCommit.commit?.tree?.sha, "head commit tree SHA");
  if (headTree !== null && headTree !== undefined) {
    requireCondition(resolvedHeadTree === oid(headTree, "headTree"), "Head commit tree mismatch");
  }
  verifyCommitPrincipalNotController(headCommit, policy, "headCommit");

  const prCommits = await api.get(`pulls/${pr.number}/commits?per_page=10`, { deadline });
  requireCondition(Array.isArray(prCommits) && prCommits.length === 1, `Pull request #${pr.number} must have exactly 1 commit`);
  const single = prCommits[0];
  requireCondition(isObj(single) && oid(single.sha, "PR commit SHA") === headSha, "PR commit SHA mismatch");
  requireCondition(
    Array.isArray(single.parents) &&
      single.parents.length === 1 &&
      oid(single.parents[0]?.sha, "PR commit parent SHA") === baseSha,
    `PR commit ${headSha} parent must equal base ${baseSha}`,
  );
  requireCondition(
    oid(single.commit?.tree?.sha, "PR commit tree SHA") === resolvedHeadTree,
    "PR commit tree mismatch",
  );
  verifyCommitPrincipalNotController(single, policy, "prCommit");
  return { headCommit, headTree: resolvedHeadTree };
}
