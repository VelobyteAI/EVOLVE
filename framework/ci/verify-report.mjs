import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import {
  appendOutput,
  defaultRunCommand,
  ensureDirNoSymlinks,
  ensureRegularFileNoSymlinks,
  oid,
  positiveInt,
  readJsonRegularFile,
  requireCondition,
  sanitizedEnv,
} from "./verify-common.mjs";
import {
  checkRemainingSeconds,
  computeOriginAndDeadline,
  createGitHubClient,
  verifyPullRequestIdentity,
} from "./verify-budget.mjs";
import { runGit, verifyPrObjects } from "./verify-git.mjs";

const PROTECTED_BASE_FILES = [
  "framework/ci/verify-common.mjs",
  "framework/ci/verify-budget.mjs",
  "framework/ci/verify-git.mjs",
  "framework/ci/verify-report.mjs",
];

function validateOptionalReceipt(outDir, { base, head, tree }) {
  const receiptPath = path.join(outDir, "receipt.json");
  let stat;
  try {
    stat = fs.lstatSync(receiptPath);
  } catch (err) {
    if (err?.code === "ENOENT") return;
    throw err;
  }
  requireCondition(!stat.isSymbolicLink() && stat.isFile(), "Invalid gate receipt.json");
  const receipt = readJsonRegularFile(receiptPath, "gate receipt.json");
  if ("base" in receipt) {
    requireCondition(oid(receipt.base, "receipt base") === base, "Receipt base mismatch");
  }
  if ("head" in receipt) {
    requireCondition(oid(receipt.head, "receipt head") === head, "Receipt head mismatch");
  }
  if ("candidate" in receipt) {
    requireCondition(oid(receipt.candidate, "receipt candidate") === head, "Receipt candidate mismatch");
  }
  if (tree && "tree" in receipt) {
    requireCondition(oid(receipt.tree, "receipt tree") === tree, "Receipt tree mismatch");
  }
}

export async function cmdVerifyReport({
  env = process.env,
  api = null,
  runCmd = defaultRunCommand,
  nowFn = () => Math.floor(Date.now() / 1000),
} = {}) {
  const repoDir = path.resolve(env.GITHUB_WORKSPACE || ".");
  const base = oid(env.BASE, "BASE");
  const candidate = oid(env.CANDIDATE, "CANDIDATE");
  const eventName = env.EVENT_NAME || env.GITHUB_EVENT_NAME;
  requireCondition(
    eventName === "pull_request" || eventName === "merge_group",
    `Unsupported verify event: ${eventName}`,
  );
  const outerDeadline = env.DEADLINE !== undefined && env.DEADLINE !== "" ? positiveInt(env.DEADLINE, "DEADLINE") : null;
  requireCondition(
    oid(runGit(repoDir, ["rev-parse", "HEAD"], runCmd, { deadline: outerDeadline, timeoutMs: 15000, nowFn }).trim(), "HEAD") === base,
    "Checked out workspace does not match protected BASE",
  );
  for (const relPath of PROTECTED_BASE_FILES) {
    ensureRegularFileNoSymlinks(repoDir, relPath);
  }

  const repoFullName = env.GITHUB_REPOSITORY;
  const repoId = positiveInt(env.GITHUB_REPOSITORY_ID, "GITHUB_REPOSITORY_ID");
  const currentRunId = positiveInt(env.GITHUB_RUN_ID, "GITHUB_RUN_ID");
  const prHead = eventName === "pull_request" ? oid(env.PR_HEAD, "PR_HEAD") : candidate;
  const prNumber = eventName === "pull_request" ? positiveInt(env.PR_NUMBER, "PR_NUMBER") : null;
  const prId = eventName === "pull_request" && env.PR_ID ? positiveInt(env.PR_ID, "PR_ID") : null;
  const client = api ?? createGitHubClient({ token: env.GH_TOKEN, repo: repoFullName, nowFn });

  const budget = await computeOriginAndDeadline({
    api: client,
    repoId,
    headSha: prHead,
    currentRunId,
    eventName,
    prNumber,
    prId,
    nowFn,
    outerDeadline,
  });

  if (eventName === "pull_request" && prId !== null) {
    await verifyPullRequestIdentity({
      api: client,
      repoId,
      prNumber,
      prId,
      prHead,
      deadline: budget.deadline,
    });
  }

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "git fetch" });
  const verified = verifyPrObjects(
    repoDir,
    {
      eventName,
      base,
      candidate,
      prHead,
      prNumber,
      token: env.GH_TOKEN || "",
      serverUrl: env.GITHUB_SERVER_URL || "https://github.com",
      deadline: budget.deadline,
      nowFn,
    },
    runCmd,
  );
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post git fetch" });

  let gateMissing = false;
  try {
    const gateStat = fs.lstatSync(path.join(repoDir, "framework/ci/gate.sh"));
    requireCondition(!gateStat.isSymbolicLink(), "Symlink disallowed in path: framework/ci/gate.sh");
  } catch (err) {
    if (err?.code === "ENOENT") {
      gateMissing = true;
    } else {
      throw err;
    }
  }
  if (gateMissing) {
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "bootstrap completion" });
    appendOutput(env.GITHUB_OUTPUT, "lane", "framework");
    appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
    return { lane: "framework", bootstrap: true, deadline: budget.deadline };
  }
  ensureRegularFileNoSymlinks(repoDir, "framework/ci/gate.sh");

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "gate classify" });
  const gateNoTokenEnv = sanitizedEnv(env, { allowToken: false });
  const lane = runCmd("bash", ["framework/ci/gate.sh", "classify", base, verified.verifyHead], {
    cwd: repoDir,
    env: gateNoTokenEnv,
    deadline: budget.deadline,
    nowFn,
  }).trim();
  requireCondition(lane === "framework" || lane === "implementation", `Unexpected classifier lane: ${lane}`);
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate classify" });

  if (lane === "framework") {
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "framework lane completion" });
    appendOutput(env.GITHUB_OUTPUT, "lane", "framework");
    appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
    return { lane: "framework", deadline: budget.deadline };
  }

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "gate preflight" });
  runCmd("bash", ["framework/ci/gate.sh", "preflight", base, verified.verifyHead], {
    cwd: repoDir,
    env: gateNoTokenEnv,
    deadline: budget.deadline,
    nowFn,
  });
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate preflight" });

  ensureRegularFileNoSymlinks(repoDir, "framework/ci/sdk.sh");
  const workRoot = fs.mkdtempSync(path.join(env.RUNNER_TEMP || "/tmp", "evolve-report-"));
  try {
    const sdkDest = path.join(workRoot, "sdk-bundle");
    const outDir = path.join(workRoot, "out");
    fs.mkdirSync(outDir, { mode: 0o700 });

    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "sdk.sh" });
    runCmd("bash", ["framework/ci/sdk.sh", sdkDest], {
      cwd: repoDir,
      env: sanitizedEnv(env, { allowToken: true }),
      deadline: budget.deadline,
      nowFn,
    });
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post sdk.sh" });
    ensureDirNoSymlinks(path.join(sdkDest, "sdk"), "SDK directory");
    ensureRegularFileNoSymlinks(sdkDest, "source.tar.gz");

    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "gate verify" });
    const verifyEnv = { ...gateNoTokenEnv, EVOLVE_SDK_DIR: sdkDest };
    runCmd(
      "bash",
      ["framework/ci/gate.sh", "verify", base, verified.verifyHead, outDir, String(budget.deadline)],
      { cwd: repoDir, env: verifyEnv, deadline: budget.deadline, nowFn },
    );
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate verify" });
    validateOptionalReceipt(outDir, { base, head: verified.verifyHead, tree: verified.treeSha });
  } finally {
    fs.rmSync(workRoot, { recursive: true, force: true });
  }

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "implementation lane completion" });
  appendOutput(env.GITHUB_OUTPUT, "lane", "implementation");
  appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
  return { lane: "implementation", deadline: budget.deadline };
}

export async function main() {
  await cmdVerifyReport();
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(err?.stack || err?.message || String(err));
    process.exit(1);
  });
}
