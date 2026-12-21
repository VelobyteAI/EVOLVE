import path from "node:path";
import { pathToFileURL } from "node:url";
import {
  BUDGET_SECONDS,
  VERIFY_WORKFLOW_PATH,
  appendOutput,
  defaultRunCommand,
  oid,
  parseIsoEpochSeconds,
  positiveInt,
  requireCondition,
} from "./verify-common.mjs";

export function checkRemainingSeconds(
  deadline,
  { nowEpoch = Math.floor(Date.now() / 1000), minSeconds = 1, stage = "verification" } = {},
) {
  const validDeadline = positiveInt(deadline, "deadline");
  const validMin = positiveInt(minSeconds, "minSeconds");
  const remaining = validDeadline - nowEpoch;
  requireCondition(remaining >= validMin, `Verification budget (600s) expired before ${stage} (${remaining}s remaining)`);
  return remaining;
}

export function createGitHubClient({
  token,
  repo,
  apiBase = "https://api.github.com",
  fetchImpl = globalThis.fetch,
  allowCustomBase = false,
  requestTimeoutMs = 15000,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  requireCondition(typeof token === "string" && token.length > 0, "Missing GH_TOKEN");
  requireCondition(typeof repo === "string" && /^[^/]+\/[^/]+$/.test(repo), "Invalid repository name");
  const cleanBase = apiBase.replace(/\/+$/, "");
  if (!allowCustomBase) {
    requireCondition(cleanBase === "https://api.github.com", "Unexpected GitHub API base");
  }
  requireCondition(typeof fetchImpl === "function", "Missing fetch implementation");
  const maxReqMs = positiveInt(requestTimeoutMs, "requestTimeoutMs");

  async function get(resourcePath, { deadline = null } = {}) {
    const cleanPath = resourcePath.replace(/^\/+/, "");
    const url = `${cleanBase}/repos/${repo}/${cleanPath}`;
    let timeoutMs = maxReqMs;
    if (deadline !== null && deadline !== undefined) {
      const rem = checkRemainingSeconds(deadline, {
        nowEpoch: nowFn(),
        minSeconds: 1,
        stage: `GitHub API GET ${cleanPath}`,
      });
      timeoutMs = Math.min(maxReqMs, rem * 1000);
    }

    const controller = new AbortController();
    let timerId;
    const timeoutPromise = new Promise((_, reject) => {
      timerId = setTimeout(() => {
        controller.abort();
        reject(new Error(`GitHub API GET ${cleanPath} timed out after ${timeoutMs}ms`));
      }, timeoutMs);
    });

    const doFetch = async () => {
      const response = await fetchImpl(url, {
        method: "GET",
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${token}`,
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "EVOLVE-ci-verify",
        },
        redirect: "error",
        signal: controller.signal,
      });
      const text = await response.text();
      if (!response.ok) {
        throw new Error(`GitHub API GET ${cleanPath} failed (${response.status}): ${text.slice(0, 500)}`);
      }
      return JSON.parse(text);
    };

    let data;
    const fetchPromise = doFetch();
    fetchPromise.catch(() => {});
    try {
      data = await Promise.race([fetchPromise, timeoutPromise]);
    } finally {
      clearTimeout(timerId);
    }

    if (deadline !== null && deadline !== undefined) {
      checkRemainingSeconds(deadline, {
        nowEpoch: nowFn(),
        minSeconds: 1,
        stage: `post GitHub API GET ${cleanPath}`,
      });
    }
    return data;
  }

  return { get };
}

function matchesPrAssociation(pullRequests, prNumber, repoId, prId) {
  if (prNumber === null || !Array.isArray(pullRequests) || pullRequests.length === 0) {
    return true;
  }
  return pullRequests.some(
    (p) =>
      p &&
      p.number === prNumber &&
      (p.base?.repo?.id === undefined || p.base.repo.id === repoId) &&
      (prId === null || p.id === undefined || p.id === prId),
  );
}

export async function computeOriginAndDeadline({
  api,
  repoId,
  headSha,
  currentRunId,
  eventName = "pull_request",
  prNumber = null,
  prId = null,
  nowEpoch = null,
  nowFn = () => Math.floor(Date.now() / 1000),
  outerDeadline = null,
  maxPages = 10,
}) {
  const getNow = typeof nowEpoch === "number" ? () => nowEpoch : nowFn;
  if (outerDeadline !== null && outerDeadline !== undefined) {
    checkRemainingSeconds(outerDeadline, { nowEpoch: getNow(), minSeconds: 1, stage: "origin verification precheck" });
  }

  const currentRun = await api.get(`actions/runs/${currentRunId}`, { deadline: outerDeadline });
  requireCondition(currentRun && typeof currentRun === "object", "Missing current workflow run");
  requireCondition(currentRun.repository?.id === repoId, "Current workflow run repository mismatch");
  requireCondition(oid(currentRun.head_sha, "currentRun head_sha") === headSha, "Current workflow run head SHA mismatch");
  if (currentRun.event !== undefined) {
    requireCondition(currentRun.event === eventName, "Current workflow run event mismatch");
  }
  requireCondition(
    matchesPrAssociation(currentRun.pull_requests, prNumber, repoId, prId),
    "Current workflow run PR identity mismatch",
  );

  const currentCreatedAt = parseIsoEpochSeconds(currentRun.created_at, "workflow run created_at");
  const trustedTimes = [currentCreatedAt];
  let preliminaryDeadline = currentCreatedAt + BUDGET_SECONDS;
  if (outerDeadline !== null && outerDeadline !== undefined) {
    preliminaryDeadline = Math.min(preliminaryDeadline, positiveInt(outerDeadline, "outerDeadline"));
  }
  requireCondition(getNow() >= currentCreatedAt - 5, "Clock precedes trusted workflow origin");
  checkRemainingSeconds(preliminaryDeadline, { nowEpoch: getNow(), minSeconds: 1, stage: "current run budget" });

  if (eventName === "pull_request" || eventName === "merge_group") {
    let collected = 0;
    let totalCount = null;
    for (let page = 1; page <= maxPages; page += 1) {
      checkRemainingSeconds(preliminaryDeadline, {
        nowEpoch: getNow(),
        minSeconds: 1,
        stage: `workflow run history page ${page}`,
      });
      const queryPath =
        page === 1
          ? `actions/runs?head_sha=${headSha}&per_page=100`
          : `actions/runs?head_sha=${headSha}&per_page=100&page=${page}`;
      const runsResp = await api.get(queryPath, { deadline: preliminaryDeadline });
      requireCondition(runsResp && Array.isArray(runsResp.workflow_runs), "Invalid workflow run history response");
      if (runsResp.total_count !== undefined) {
        totalCount = Number(runsResp.total_count);
      }
      const batch = runsResp.workflow_runs;
      collected += batch.length;

      for (const run of batch) {
        if (!run || typeof run !== "object") continue;
        if (run.repository?.id !== repoId) continue;
        if (run.head_sha !== headSha) continue;
        if (run.event !== "pull_request" && run.event !== "merge_group") continue;
        const sameWorkflow =
          run.path === VERIFY_WORKFLOW_PATH ||
          (currentRun.path && run.path === currentRun.path) ||
          (currentRun.workflow_id && run.workflow_id === currentRun.workflow_id);
        if (!sameWorkflow) continue;
        if (!matchesPrAssociation(run.pull_requests, prNumber, repoId, prId)) {
          continue;
        }
        const runCreatedAt = parseIsoEpochSeconds(run.created_at, "associated workflow run created_at");
        trustedTimes.push(runCreatedAt);
        preliminaryDeadline = Math.min(preliminaryDeadline, runCreatedAt + BUDGET_SECONDS);
      }

      if (batch.length < 100 || (totalCount !== null && collected >= totalCount)) {
        break;
      }
    }

    if (totalCount !== null && collected < totalCount) {
      throw new Error("Incomplete workflow run history for trusted origin");
    }
  }

  const origin = Math.min(...trustedTimes);
  let deadline = origin + BUDGET_SECONDS;
  if (outerDeadline !== null && outerDeadline !== undefined) {
    deadline = Math.min(deadline, positiveInt(outerDeadline, "outerDeadline"));
  }
  const finalNow = getNow();
  requireCondition(finalNow >= origin - 5, "Clock precedes trusted workflow origin");
  const remaining = checkRemainingSeconds(deadline, { nowEpoch: finalNow, minSeconds: 1, stage: "origin verification" });
  return { origin, deadline, remaining };
}

export async function verifyPullRequestIdentity({
  api,
  repoId,
  prNumber,
  prId = null,
  prHead,
  deadline = null,
}) {
  const num = positiveInt(prNumber, "PR_NUMBER");
  const expectedHead = oid(prHead, "PR_HEAD");
  const pr = await api.get(`pulls/${num}`, { deadline });
  requireCondition(pr && typeof pr === "object", "Missing pull request metadata");
  requireCondition(pr.number === num, "Pull request number mismatch");
  requireCondition(pr.base?.repo?.id === repoId, "Pull request base repository mismatch");
  if (prId !== null && prId !== undefined) {
    requireCondition(pr.id === positiveInt(prId, "PR_ID"), "Immutable pull request ID mismatch");
  }
  requireCondition(oid(pr.head?.sha, "pull request head SHA") === expectedHead, "Pull request head SHA moved; refresh before verification");
  return pr;
}

export async function cmdCheckDeadline({
  env = process.env,
  api = null,
  minSeconds = 1,
  nowFn = () => Math.floor(Date.now() / 1000),
} = {}) {
  const eventName = env.EVENT_NAME || env.GITHUB_EVENT_NAME || "";
  const repoFullName = env.GITHUB_REPOSITORY;
  const repoId = positiveInt(env.GITHUB_REPOSITORY_ID, "GITHUB_REPOSITORY_ID");
  const currentRunId = positiveInt(env.GITHUB_RUN_ID, "GITHUB_RUN_ID");
  const headSha = oid(
    eventName === "pull_request" ? env.PR_HEAD : (env.CANDIDATE || env.GITHUB_SHA),
    "headSha",
  );
  const prNumber = eventName === "pull_request" ? positiveInt(env.PR_NUMBER, "PR_NUMBER") : null;
  const prId = eventName === "pull_request" && env.PR_ID ? positiveInt(env.PR_ID, "PR_ID") : null;
  const outerDeadline = env.DEADLINE !== undefined && env.DEADLINE !== "" ? positiveInt(env.DEADLINE, "DEADLINE") : null;
  const client = api ?? createGitHubClient({ token: env.GH_TOKEN, repo: repoFullName, nowFn });

  const budget = await computeOriginAndDeadline({
    api: client,
    repoId,
    headSha,
    currentRunId,
    eventName,
    prNumber,
    prId,
    nowFn,
    outerDeadline,
  });

  const remaining = checkRemainingSeconds(budget.deadline, {
    nowEpoch: nowFn(),
    minSeconds,
    stage: env.BUDGET_STAGE || "job stage",
  });
  if (env.GITHUB_OUTPUT) {
    appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
  }
  return { deadline: budget.deadline, remaining };
}

export async function main(argv = process.argv.slice(2)) {
  const command = argv[0];
  if (command === "require-remaining") {
    const deadline = positiveInt(argv[1], "DEADLINE");
    const minSeconds = argv[2] ? positiveInt(argv[2], "MIN_SECONDS") : 1;
    const stage = argv[3] || "command";
    const remaining = checkRemainingSeconds(deadline, { minSeconds, stage });
    process.stdout.write(`${remaining}\n`);
    return;
  }
  if (command === "check-deadline") {
    const minSeconds = argv[1] ? positiveInt(argv[1], "MIN_SECONDS") : 1;
    const res = await cmdCheckDeadline({ minSeconds });
    process.stdout.write(`${res.deadline}\n`);
    return;
  }
  if (command === "run-bounded") {
    const deadline = positiveInt(argv[1], "DEADLINE");
    const stage = argv[2] || "bounded command";
    requireCondition(argv[3] === "--" && argv[4], "Usage: run-bounded <DEADLINE> <STAGE> -- <CMD> [ARGS...]");
    const cmd = argv[4];
    const cmdArgs = argv.slice(5);
    checkRemainingSeconds(deadline, { minSeconds: 1, stage });
    defaultRunCommand(cmd, cmdArgs, { deadline, stdio: "inherit" });
    checkRemainingSeconds(deadline, { minSeconds: 1, stage: `post-${stage}` });
    return;
  }
  throw new Error(`Unknown budget command: ${command ?? "(none)"}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(err?.stack || err?.message || String(err));
    process.exit(1);
  });
}
