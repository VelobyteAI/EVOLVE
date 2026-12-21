import { createHash } from "node:crypto";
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

const sha256Hex = (buf) => createHash("sha256").update(buf).digest("hex");
const hex64 = (v, l) => (requireCondition(typeof v === "string" && /^[0-9a-f]{64}$/.test(v), `Invalid ${l} SHA256`), v);
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const nonEmpty = (v) => typeof v === "string" && v.length > 0;

function readVerifiedSide(outDir, side) {
  const imageBuf = fs.readFileSync(ensureRegularFileNoSymlinks(outDir, `${side}/evolve`));
  requireCondition(imageBuf.length > 0, `Empty ${side}/evolve`);
  const imageSha = sha256Hex(imageBuf);
  const raw = fs.readFileSync(ensureRegularFileNoSymlinks(outDir, `${side}/proof-hashes.txt`), "utf8");
  requireCondition(raw.length > 0 && raw.endsWith("\n"), `Invalid ${side}/proof-hashes.txt`);
  const byNorm = new Map();
  for (const line of raw.slice(0, -1).split("\n")) {
    const m = /^([0-9a-f]{64})  ([^\r\n]+)$/.exec(line);
    requireCondition(m !== null, `Invalid line in ${side}/proof-hashes.txt`);
    const rel = m[2].startsWith("bazel-out/k8-fastbuild/bin/") ? m[2].slice(27) : m[2];
    requireCondition(rel && !rel.startsWith("/") && !rel.split("/").includes("..") && !byNorm.has(rel), `Invalid entry in ${side}/proof-hashes.txt`);
    byNorm.set(rel, m[1]);
  }
  requireCondition(byNorm.get("entry/entry.verdict") === imageSha, `Verdict mismatch in ${side}/proof-hashes.txt`);
  const canonical = [...byNorm.entries()].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0)).map(([k, v]) => `${v}  ${k}\n`).join("");
  return { imageSha, proofSha: sha256Hex(Buffer.from(canonical, "utf8")) };
}

export function validateTransportReceipt(outDir, { base, head, tree, baseTree, preflight, policySha256 }) {
  requireCondition(
    isObj(preflight) && nonEmpty(preflight.key) && nonEmpty(preflight.workload) && nonEmpty(preflight.base_crate) &&
      nonEmpty(preflight.generator) && (preflight.mode === "delta" || preflight.mode === "crate") &&
      (preflight.caller === null || nonEmpty(preflight.caller)),
    "Invalid gate preflight output",
  );
  const receipt = readJsonRegularFile(path.join(outDir, "receipt.json"), "gate receipt.json");
  const { qualification: q, target, provider, proof, build, predecessor: pred, registry: reg, benchmark: bench } = receipt;
  requireCondition(receipt.schema === "evolve.ci.receipt.v1", "Unexpected receipt schema");
  requireCondition(
    isObj(q) && q.level === "local_qualification" && q.authenticated_publication === false && q.challenge_verified === false,
    "Receipt missing explicit local-only qualification",
  );
  requireCondition(oid(receipt.base, "receipt base") === base && oid(receipt.head, "receipt head") === head && receipt.base !== receipt.head, "Receipt commit mismatch");
  requireCondition(oid(receipt.tree, "receipt tree") === tree && oid(receipt.base_tree, "receipt base_tree") === baseTree, "Receipt tree mismatch");
  requireCondition(
    receipt.key === preflight.key && isObj(provider) && provider.key === preflight.key && provider.mode === preflight.mode &&
      isObj(target) && target.workload === preflight.workload && target.mode === preflight.mode &&
      target.caller === preflight.caller && target.base_crate === preflight.base_crate &&
      hex64(target.policy_sha256, "target.policy_sha256") === hex64(policySha256, "policy_sha256"),
    "Receipt target or policy mismatch",
  );
  const before = readVerifiedSide(outDir, "before"), after = readVerifiedSide(outDir, "after");
  requireCondition(before.imageSha !== after.imageSha, "Verified images must be distinct");
  requireCondition(
    isObj(proof) && isObj(build) && isObj(pred) && isObj(reg) &&
      hex64(proof.before_sha256, "proof.before_sha256") === before.proofSha && hex64(proof.after_sha256, "proof.after_sha256") === after.proofSha &&
      hex64(proof.before_verdict_sha256, "proof.before_verdict_sha256") === before.imageSha && hex64(proof.after_verdict_sha256, "proof.after_verdict_sha256") === after.imageSha &&
      hex64(build.before_artifact_sha256, "build.before_artifact_sha256") === before.imageSha && hex64(build.after_artifact_sha256, "build.after_artifact_sha256") === after.imageSha &&
      hex64(pred.proof_sha256, "predecessor.proof_sha256") === before.proofSha && hex64(pred.verdict_sha256, "predecessor.verdict_sha256") === before.imageSha &&
      hex64(pred.artifact_sha256, "predecessor.artifact_sha256") === before.imageSha && hex64(reg.proof, "registry.proof") === after.proofSha &&
      hex64(reg.artifact, "registry.artifact") === after.imageSha,
    "Receipt image or proof hash mismatch",
  );
  const obj = isObj(bench) ? bench.objective : null;
  requireCondition(
    isObj(bench) && bench.workload_id === preflight.workload && bench.generator === preflight.generator &&
      isObj(obj) && nonEmpty(obj.caller) && obj.verdict_byte === "01" &&
      hex64(obj.artifact_sha256, "objective.artifact_sha256") === hex64(build.objective_artifact_sha256, "build.objective_artifact_sha256") &&
      obj.artifact_sha256 === hex64(proof.objective_verdict_sha256, "proof.objective_verdict_sha256") &&
      hex64(obj.proof_sha256, "objective.proof_sha256") === hex64(proof.objective_sha256, "proof.objective_sha256"),
    "Receipt objective verdict mismatch",
  );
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
  const preflight = JSON.parse(runCmd("bash", ["framework/ci/gate.sh", "preflight", base, verified.verifyHead], { cwd: repoDir, env: gateNoTokenEnv, deadline: budget.deadline, nowFn }));
  checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "post gate preflight" });
  const baseTree = oid(runGit(repoDir, ["rev-parse", `${base}^{tree}`], runCmd, { deadline: budget.deadline, timeoutMs: 15000, nowFn }).trim(), "base tree");
  const policySha256 = sha256Hex(fs.readFileSync(ensureRegularFileNoSymlinks(repoDir, "framework/ci/policy.json")));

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
    validateTransportReceipt(outDir, { base, head: verified.verifyHead, tree: verified.treeSha, baseTree, preflight, policySha256 });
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
