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
  requireCondition,
  sanitizedEnv,
} from "./verify-common.mjs";
import {
  checkRemainingSeconds,
  computeOriginAndDeadline,
  createGitHubClient,
  verifyPullRequestIdentity,
} from "./verify-budget.mjs";
import { ensureFullHistory, runGit, verifyPrObjects } from "./verify-git.mjs";
import {
  sha256Hex,
  validateObservation,
  validateSubject,
  validateTransportReceipt,
  verifyGateEvidence,
} from "./verify-evidence.mjs";
import {
  deriveReportEvidence,
  validateAdmitTransition,
  validatePreAdmitQuery,
} from "./verify-transition.mjs";
import {
  captureVerifiedEvidenceBundle,
  resolveExportDestination,
  writeVerifiedEvidenceBundle,
} from "./verify-evidence-export.mjs";

const PROTECTED_BASE_FILES = [
  "framework/ci/verify-common.mjs",
  "framework/ci/verify-budget.mjs",
  "framework/ci/verify-git.mjs",
  "framework/ci/verify-evidence.mjs",
  "framework/ci/verify-transition.mjs",
  "framework/ci/verify-report.mjs",
];

const PROTECTED_ADMIT_FILES = [
  "evolve",
  "framework/ci/sdk.sh",
  "framework/ci/check.sh",
  "framework/ci/install.sh",
  "framework/ci/git_io.sh",
  "framework/launch/__init__.py",
  "framework/launch/launcher.py",
  "framework/launch/operator.py",
  "framework/launch/packet.py",
  "framework/launch/sealing.py",
];

const ISOLATED_ENV_DELETE = [
  "EVOLVE_CHECK_DIR",
  "EVOLVE_CHECK_OUT",
  "EVOLVE_ADMIT_GATE_OUT",
  "EVOLVE_EVIDENCE_EXPORT_DIR",
  "EVOLVE_SDK_ARCHIVE",
  "EVOLVE_TOOLCHAIN_REPO",
  "EVOLVE_BWRAP_BIN",
];

async function verifyCurrentPullRequest({ eventName, client, repoId, prNumber, prId, prHead, base, deadline }) {
  if (eventName !== "pull_request") {
    return;
  }
  const pr = await verifyPullRequestIdentity({
    api: client,
    repoId,
    prNumber,
    prId,
    prHead,
    deadline,
  });
  requireCondition(
    oid(pr?.base?.sha, "pull request base SHA") === base,
    "Pull request base SHA moved; refresh before verification",
  );
}

function isGateScriptMissing(repoDir) {
  try {
    const gateStat = fs.lstatSync(path.join(repoDir, "framework/ci/gate.sh"));
    requireCondition(!gateStat.isSymbolicLink(), "Symlink disallowed in path: framework/ci/gate.sh");
    return false;
  } catch (err) {
    if (err?.code === "ENOENT") {
      return true;
    }
    throw err;
  }
}

function runIsolatedAdmission({
  repoDir,
  env,
  gateNoTokenEnv,
  runCmd,
  nowFn,
  deadline,
  base,
  verifyHead,
  treeSha,
  baseTree,
  preflight,
  policySha256,
  exportDest = null,
}) {
  const workRoot = fs.mkdtempSync(path.join(env.RUNNER_TEMP || "/tmp", "evolve-report-"));
  try {
    fs.chmodSync(workRoot, 0o700);
    const realWork = fs.realpathSync(workRoot);
    const realRepo = fs.realpathSync(repoDir);
    requireCondition(
      realWork !== realRepo && !realWork.startsWith(`${realRepo}${path.sep}`),
      "Temporary work area must be outside repository",
    );
    if (exportDest !== null) {
      resolveExportDestination(exportDest, { repoDir, workRoot: realWork });
    }
    const sdkDest = path.join(realWork, "sdk-bundle");
    const storeDir = path.join(realWork, "store");
    const outDir = path.join(realWork, "out");
    const workTmp = path.join(realWork, "tmp");
    fs.mkdirSync(workTmp, { mode: 0o700 });

    const sdkEnv = { ...sanitizedEnv(env, { allowToken: true }), TMPDIR: workTmp };
    for (const k of ISOLATED_ENV_DELETE) {
      delete sdkEnv[k];
    }

    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "sdk.sh" });
    runCmd("bash", ["framework/ci/sdk.sh", sdkDest], {
      cwd: repoDir,
      env: sdkEnv,
      deadline,
      nowFn,
    });
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post sdk.sh" });
    ensureDirNoSymlinks(sdkDest, "SDK bundle directory");
    ensureDirNoSymlinks(path.join(sdkDest, "sdk"), "SDK directory");
    ensureRegularFileNoSymlinks(sdkDest, "source.tar.gz");

    const evolveEnv = { ...gateNoTokenEnv };
    for (const k of ISOLATED_ENV_DELETE) {
      delete evolveEnv[k];
    }
    if (sdkEnv.GITHUB_ACTIONS === "true" || sdkEnv.CI === "true") {
      const bwrapPath = ensureRegularFileNoSymlinks(sdkDest, "bwrap");
      fs.accessSync(bwrapPath, fs.constants.X_OK);
      evolveEnv.EVOLVE_BWRAP_BIN = bwrapPath;
    }
    evolveEnv.EVOLVE_SDK_DIR = sdkDest;
    evolveEnv.EVOLVE_RATTLE_SOURCE = path.join(sdkDest, "source.tar.gz");
    evolveEnv.EVOLVE_DEADLINE = String(deadline);
    evolveEnv.TMPDIR = workTmp;

    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "evolve check" });
    runCmd("./evolve", ["check", storeDir], { cwd: repoDir, env: evolveEnv, deadline, nowFn });
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post evolve check" });
    ensureDirNoSymlinks(storeDir, "evolve store");

    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "pre-admit evolve query" });
    const preQueryStdout = runCmd("./evolve", ["query", storeDir, "0".repeat(64)], {
      cwd: repoDir,
      env: evolveEnv,
      deadline,
      nowFn,
    });
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post pre-admit evolve query" });
    const preState = validatePreAdmitQuery(preQueryStdout);

    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "evolve admit" });
    const admitStdout = runCmd("./evolve", ["admit", storeDir, base, verifyHead], {
      cwd: repoDir,
      env: { ...evolveEnv, EVOLVE_ADMIT_GATE_OUT: outDir },
      deadline,
      nowFn,
    });
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post evolve admit" });
    ensureDirNoSymlinks(outDir, "admit gate output");

    const evidence = verifyGateEvidence(outDir, {
      base,
      head: verifyHead,
      tree: treeSha,
      baseTree,
      preflight,
      policySha256,
      deadline,
    });

    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "persisted evolve query" });
    const postQueryStdout = runCmd("./evolve", ["query", storeDir, evidence.law], {
      cwd: repoDir,
      env: evolveEnv,
      deadline,
      nowFn,
    });
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post persisted evolve query" });

    const { queryOut } = validateAdmitTransition(admitStdout, {
      base,
      head: verifyHead,
      receipt: evidence.receipt,
      receiptSha: evidence.receiptSha,
      prevGeneration: preState.generation,
      prevSnapshot: preState.snapshot,
      queryStdout: postQueryStdout,
    });
    requireCondition(
      oid(runGit(repoDir, ["rev-parse", "HEAD"], runCmd, { deadline, timeoutMs: 15000, nowFn }).trim(), "HEAD") === base,
      "Checked out workspace mutated during admission",
    );
    const evidenceOutputs = deriveReportEvidence({
      base,
      head: verifyHead,
      baseTree,
      headTree: treeSha,
      preState,
      queryOut,
      evidence,
      policySha256,
    });
    const capturedExport =
      exportDest !== null
        ? captureVerifiedEvidenceBundle(outDir, {
            base,
            head: verifyHead,
            baseTree,
            headTree: treeSha,
            preflight,
            policySha256,
            deadline,
            evidenceOutputs,
            receipt: evidence.receipt,
          })
        : null;
    return { evidenceOutputs, capturedExport };
  } finally {
    fs.rmSync(workRoot, { recursive: true, force: true });
  }
}

export async function cmdVerifyReport({
  env = process.env,
  api = null,
  runCmd = defaultRunCommand,
  nowFn = () => Math.floor(Date.now() / 1000),
  evidenceExportDir = null,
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
  const prId = eventName === "pull_request" ? positiveInt(env.PR_ID, "PR_ID") : null;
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

  const prCheck = { eventName, client, repoId, prNumber, prId, prHead, base, deadline: budget.deadline };
  await verifyCurrentPullRequest(prCheck);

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
      env,
      deadline: budget.deadline,
      nowFn,
    },
    runCmd,
  );
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post git fetch" });

  if (isGateScriptMissing(repoDir)) {
    await verifyCurrentPullRequest(prCheck);
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "bootstrap completion" });
    appendOutput(env.GITHUB_OUTPUT, "lane", "framework");
    appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
    return { lane: "framework", bootstrap: true, deadline: budget.deadline };
  }
  ensureRegularFileNoSymlinks(repoDir, "framework/ci/gate.sh");

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "gate classify" });
  const gateNoTokenEnv = sanitizedEnv(env, { allowToken: false });
  delete gateNoTokenEnv.EVOLVE_EVIDENCE_EXPORT_DIR;
  const exportDest =
    evidenceExportDir ??
    (env.EVOLVE_EVIDENCE_EXPORT_DIR !== undefined && env.EVOLVE_EVIDENCE_EXPORT_DIR !== ""
      ? env.EVOLVE_EVIDENCE_EXPORT_DIR
      : null);
  const lane = runCmd("bash", ["framework/ci/gate.sh", "classify", base, verified.verifyHead], {
    cwd: repoDir,
    env: gateNoTokenEnv,
    deadline: budget.deadline,
    nowFn,
  }).trim();
  requireCondition(lane === "framework" || lane === "implementation", `Unexpected classifier lane: ${lane}`);
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate classify" });

  if (lane === "framework") {
    await verifyCurrentPullRequest(prCheck);
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "framework lane completion" });
    appendOutput(env.GITHUB_OUTPUT, "lane", "framework");
    appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
    return { lane: "framework", deadline: budget.deadline };
  }

  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "gate preflight" });
  const preflight = JSON.parse(
    runCmd("bash", ["framework/ci/gate.sh", "preflight", base, verified.verifyHead], {
      cwd: repoDir,
      env: gateNoTokenEnv,
      deadline: budget.deadline,
      nowFn,
    }),
  );
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate preflight" });
  const baseTree = oid(runGit(repoDir, ["rev-parse", `${base}^{tree}`], runCmd, { deadline: budget.deadline, timeoutMs: 15000, nowFn }).trim(), "base tree");
  const policySha256 = sha256Hex(fs.readFileSync(ensureRegularFileNoSymlinks(repoDir, "framework/ci/policy.json")));

  for (const relPath of PROTECTED_ADMIT_FILES) {
    ensureRegularFileNoSymlinks(repoDir, relPath);
  }
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "base history verification" });
  ensureFullHistory(
    repoDir,
    {
      eventName,
      base,
      baseTree,
      candidate,
      verifyHead: verified.verifyHead,
      treeSha: verified.treeSha,
      prNumber: verified.prNumber,
      token: env.GH_TOKEN || "",
      serverUrl: env.GITHUB_SERVER_URL || "https://github.com",
      env,
      deadline: budget.deadline,
      nowFn,
    },
    runCmd,
  );
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post base history verification" });

  const { evidenceOutputs, capturedExport } = runIsolatedAdmission({
    repoDir,
    env,
    gateNoTokenEnv,
    runCmd,
    nowFn,
    deadline: budget.deadline,
    base,
    verifyHead: verified.verifyHead,
    treeSha: verified.treeSha,
    baseTree,
    preflight,
    policySha256,
    exportDest,
  });

  await verifyCurrentPullRequest(prCheck);
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "implementation lane completion" });
  const exportResult = capturedExport
    ? writeVerifiedEvidenceBundle(exportDest, capturedExport, { repoDir })
    : null;
  appendOutput(env.GITHUB_OUTPUT, "lane", "implementation");
  appendOutput(env.GITHUB_OUTPUT, "deadline", String(budget.deadline));
  for (const [k, v] of Object.entries(evidenceOutputs)) {
    appendOutput(env.GITHUB_OUTPUT, k, v);
  }
  return {
    lane: "implementation",
    deadline: budget.deadline,
    evidence: evidenceOutputs,
    ...(exportResult ? { export: exportResult } : {}),
  };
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
