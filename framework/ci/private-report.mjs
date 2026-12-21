import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import {
  appendOutput,
  defaultRunCommand,
  ensureRegularFileNoSymlinks,
  oid,
  requireCondition,
  sanitizedEnv,
} from "./verify-common.mjs";
import { checkRemainingSeconds } from "./verify-budget.mjs";
import { fetchGitRefs, isGitAncestor, isShallowRepository, resolveShallowAncestry, runGit } from "./verify-git.mjs";
import { hex64, isObj, sha256Hex } from "./verify-evidence.mjs";
import {
  EXPORT_MANIFEST_NAME,
  MAX_EVIDENCE_JSON_BYTES,
  MAX_EXPORT_TOTAL_BYTES,
  MAX_PROOF_MANIFEST_BYTES,
} from "./verify-evidence-export.mjs";
import { cmdVerifyReport } from "./verify-report.mjs";
import { PINNED_POLICY, loadPrivatePolicy } from "./private-policy.mjs";
import {
  computeTrustedOrigin,
  createPinnedApiClient,
  createReadOnlyRecoveryApi,
  createRecoveryGetDeadline,
  verifyActorEnv,
  verifyCurrentWorkflowRun,
  verifyEffectiveMainRules,
  verifyExactOneParentHead,
  verifyOperatorSetup,
  verifyPinnedRepository,
  verifyPrivatePullRequest,
  verifyTriggerEpoch,
  verifyTriggerWorkflowRun,
} from "./private-github.mjs";
import {
  buildEvidenceArtifactName,
  buildPreVerificationTicket,
  computeOptInDigest,
  computeProtectedGoal,
  parseEvidenceObject,
} from "./private-receipt.mjs";
import { verifyStoredSquashReceipt } from "./private-recovery.mjs";

function writeOutputs(outputPath, map) {
  if (!outputPath) {
    return;
  }
  for (const [key, value] of Object.entries(map)) {
    appendOutput(outputPath, key, String(value));
  }
}

function verifyGitOneParentCommit(repoDir, headRef, baseSha, headTree, runCmd, opts) {
  const rawCommit = runGit(repoDir, ["cat-file", "commit", headRef], runCmd, opts);
  const header = rawCommit.split("\n\n", 1)[0];
  const lines = header.split("\n");
  const treeLines = lines.filter((line) => line.startsWith("tree ")).map((line) => oid(line.slice(5).trim(), "head tree"));
  const parents = lines.filter((line) => line.startsWith("parent ")).map((line) => oid(line.slice(7).trim(), "head parent"));
  requireCondition(treeLines.length === 1 && treeLines[0] === headTree, "PR head commit git tree mismatch");
  requireCondition(
    parents.length === 1 && parents[0] === baseSha,
    `PR head commit must be an exact one-parent commit directly on base ${baseSha}`,
  );
}

const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

const EXPECTED_EXPORT_FILES = [
  { relPath: "subject.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "receipt.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "observation.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "measurement.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "before/proof-hashes.txt", maxBytes: MAX_PROOF_MANIFEST_BYTES },
  { relPath: "after/proof-hashes.txt", maxBytes: MAX_PROOF_MANIFEST_BYTES },
];

const DISALLOWED_EXPORT_CREDENTIAL_PATTERNS = [
  /AUTHORIZATION:\s*basic\s+[A-Za-z0-9+/=]+/i,
  /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
];

function readExportedRegularFile(rootDir, relPath, maxBytes) {
  const fullPath = ensureRegularFileNoSymlinks(rootDir, relPath);
  const fd = fs.openSync(fullPath, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const st = fs.fstatSync(fd);
    requireCondition(st.isFile() && st.size > 0 && st.size <= maxBytes, `Invalid exported file size: ${relPath}`);
    const buf = fs.readFileSync(fd);
    requireCondition(buf.length > 0 && buf.length <= maxBytes, `Invalid exported file read: ${relPath}`);
    const text = buf.toString("utf8");
    for (const pattern of DISALLOWED_EXPORT_CREDENTIAL_PATTERNS) {
      requireCondition(!pattern.test(text), `Disallowed credential pattern in exported ${relPath}`);
    }
    return { buf, sha256: sha256Hex(buf) };
  } finally {
    fs.closeSync(fd);
  }
}

function verifyExportBundle(exportResult, ev, { repoDir, expectedExportDir = null }) {
  requireCondition(isObj(exportResult) && isObj(exportResult.files), "Missing verified evidence export");
  const manifestSha = hex64(exportResult.manifestSha256, "export.manifestSha256");
  requireCondition(
    typeof exportResult.exportDir === "string" && exportResult.exportDir.length > 0,
    "Missing verified evidence export directory",
  );
  const dirStat = fs.lstatSync(exportResult.exportDir);
  requireCondition(!dirStat.isSymbolicLink() && dirStat.isDirectory(), "Invalid evidence export directory");
  const realExportDir = fs.realpathSync(exportResult.exportDir);
  const realRepo = fs.realpathSync(repoDir);
  requireCondition(
    realExportDir !== realRepo && !realExportDir.startsWith(`${realRepo}${path.sep}`),
    "Evidence export directory must be outside repository",
  );
  if (expectedExportDir) {
    requireCondition(
      realExportDir === fs.realpathSync(expectedExportDir),
      "Evidence export directory mismatch",
    );
  }
  const topEntries = fs.readdirSync(realExportDir).sort(cmpAscii);
  const expectedTop = [
    "after",
    "before",
    EXPORT_MANIFEST_NAME,
    "measurement.json",
    "observation.json",
    "receipt.json",
    "subject.json",
  ].sort(cmpAscii);
  requireCondition(
    topEntries.length === expectedTop.length && topEntries.every((name, i) => name === expectedTop[i]),
    "Unexpected or missing files in evidence export directory",
  );
  for (const sub of ["before", "after"]) {
    const subPath = path.join(realExportDir, sub);
    const subStat = fs.lstatSync(subPath);
    requireCondition(!subStat.isSymbolicLink() && subStat.isDirectory(), `Invalid evidence export ${sub} directory`);
    const subEntries = fs.readdirSync(subPath);
    requireCondition(
      subEntries.length === 1 && subEntries[0] === "proof-hashes.txt",
      `Unexpected files in evidence export ${sub} directory`,
    );
  }

  let totalBytes = 0;
  const manifestEntries = [];
  const digests = {};
  for (const spec of EXPECTED_EXPORT_FILES) {
    const item = readExportedRegularFile(realExportDir, spec.relPath, spec.maxBytes);
    totalBytes += item.buf.length;
    requireCondition(totalBytes <= MAX_EXPORT_TOTAL_BYTES, "Evidence export exceeds total size limit");
    requireCondition(
      exportResult.files[spec.relPath] === item.sha256,
      `Exported ${spec.relPath} metadata digest mismatch`,
    );
    digests[spec.relPath] = item.sha256;
    manifestEntries.push([spec.relPath, item.sha256]);
  }
  requireCondition(digests["subject.json"] === ev.subject_sha256, "Exported subject.json digest mismatch");
  requireCondition(digests["receipt.json"] === ev.receipt_sha256, "Exported receipt.json digest mismatch");
  requireCondition(digests["observation.json"] === ev.observation_sha256, "Exported observation.json digest mismatch");
  requireCondition(digests["measurement.json"] === ev.measurement_sha256, "Exported measurement.json digest mismatch");
  requireCondition(
    digests["after/proof-hashes.txt"] === ev.proof_manifest_sha256,
    "Exported after/proof-hashes.txt digest mismatch",
  );

  const canonicalManifest = manifestEntries
    .sort((a, b) => cmpAscii(a[0], b[0]))
    .map(([relPath, sha256]) => `${sha256}  ${relPath}\n`)
    .join("");
  const manifestFile = readExportedRegularFile(realExportDir, EXPORT_MANIFEST_NAME, MAX_PROOF_MANIFEST_BYTES);
  requireCondition(
    manifestFile.buf.toString("utf8") === canonicalManifest,
    "Exported manifest.sha256 content mismatch",
  );
  requireCondition(manifestFile.sha256 === manifestSha, "Exported manifest.sha256 digest mismatch");
  requireCondition(
    exportResult.manifestPath === path.join(realExportDir, EXPORT_MANIFEST_NAME),
    "Exported manifestPath mismatch",
  );
  return { manifestSha256: manifestSha, exportDir: realExportDir, files: digests };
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

function classifyFromProtectedBase({
  repoDir,
  baseSha,
  workspaceHead,
  prNumber,
  headSha,
  token,
  serverUrl,
  env,
  deadline,
  runCmd,
  nowFn,
}) {
  if (isGateScriptMissing(repoDir)) {
    return "framework";
  }
  ensureRegularFileNoSymlinks(repoDir, "framework/ci/gate.sh");
  checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "pre-classify git fetch" });
  const gitOpts = { deadline, nowFn };
  const initialShallow = isShallowRepository(repoDir, gitOpts, runCmd);
  const headRemoteRef = `refs/pull/${prNumber}/head:refs/verified/head`;
  fetchGitRefs(
    repoDir,
    [headRemoteRef],
    { token, serverUrl, env, deadline, nowFn, ...(initialShallow ? { depth: 2 } : {}) },
    runCmd,
  );
  if (!initialShallow) {
    requireCondition(!isShallowRepository(repoDir, gitOpts, runCmd), "Repository unexpectedly became shallow during fetch");
  }
  const fetchedHead = oid(runGit(repoDir, ["rev-parse", "refs/verified/head"], runCmd, gitOpts).trim(), "fetched head");
  requireCondition(fetchedHead === headSha, "Fetched PR head commit mismatch");
  resolveShallowAncestry(
    repoDir,
    baseSha,
    headSha,
    headRemoteRef,
    "refs/verified/head",
    { token, serverUrl, env, deadline, nowFn },
    runCmd,
  );
  if (baseSha !== workspaceHead) {
    requireCondition(
      isGitAncestor(repoDir, baseSha, workspaceHead, gitOpts, runCmd),
      "PR base SHA is not an ancestor of protected base",
    );
  }
  checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "gate classify" });
  const gateNoTokenEnv = sanitizedEnv(env, { allowToken: false });
  delete gateNoTokenEnv.EVOLVE_EVIDENCE_EXPORT_DIR;
  const lane = runCmd("bash", ["framework/ci/gate.sh", "classify", baseSha, "refs/verified/head"], {
    cwd: repoDir,
    env: gateNoTokenEnv,
    deadline,
    nowFn,
  }).trim();
  requireCondition(lane === "framework" || lane === "implementation", `Unexpected classifier lane: ${lane}`);
  checkRemainingSeconds(deadline, { nowEpoch: nowFn(), stage: "post gate classify" });
  return lane;
}

function assertPolicyAndOptInUnchanged(repoDir, { pinnedPolicy, policySha256, publicPolicySha256, optInSha256, env, requireOptIn }) {
  const latest = loadPrivatePolicy(repoDir, { pinnedPolicy });
  requireCondition(
    latest.policySha256 === policySha256 && latest.publicPolicySha256 === publicPolicySha256,
    "Policy changed during trusted re-verification",
  );
  if (requireOptIn && latest.policy.publication.enabled) {
    verifyOperatorSetup({ policy: latest.policy, env });
  }
  const latestOptIn = computeOptInDigest({
    policy: latest.policy,
    privatePolicySha256: latest.policySha256,
    publicPolicySha256: latest.publicPolicySha256,
    env,
  });
  requireCondition(latestOptIn.sha256 === optInSha256, "Opt-in changed during trusted re-verification");
}

function emitHumanReviewResult({
  outputPath,
  policy,
  policySha256,
  publicPolicySha256,
  optInSha256,
  lane,
  deadline,
  trig,
  current,
  pr = null,
  headSha = null,
  baseSha = null,
  ticket = null,
}) {
  const out = {
    eligible: "false",
    lane,
    human_required: "true",
    policy_enabled: String(policy.publication.enabled),
    decision: "human_review",
    decision_at: "",
    deadline: String(deadline),
    ...(pr ? { pr_number: String(pr.number), pr_id: String(pr.id), pr_head: headSha } : {}),
    trigger_run_id: String(trig.triggerRunId),
    trigger_run_attempt: String(trig.triggerRunAttempt),
    reverify_run_attempt: String(current.currentRunAttempt),
    publisher_sha256: current.publisher.sha256,
    ...(ticket ? { ticket_nonce: ticket.nonce } : {}),
    private_policy_sha256: policySha256,
    public_policy_sha256: publicPolicySha256,
    opt_in_sha256: optInSha256,
  };
  writeOutputs(outputPath, out);
  return {
    eligible: false,
    lane,
    humanRequired: true,
    recovered: false,
    decision: "human_review",
    deadline,
    ...(pr ? { prNumber: pr.number, prId: pr.id, prHead: headSha } : {}),
    triggerRunId: trig.triggerRunId,
    triggerRunAttempt: trig.triggerRunAttempt,
    reverifyRunId: current.currentRunId,
    reverifyRunAttempt: current.currentRunAttempt,
    publisherSha256: current.publisher.sha256,
    ...(ticket ? { ticket } : {}),
    ...(baseSha ? { base: baseSha, head: headSha } : {}),
    privatePolicySha256: policySha256,
    publicPolicySha256,
    optInSha256,
  };
}

function emitEligibleResult({
  outputPath,
  policy,
  policySha256,
  publicPolicySha256,
  optInSha256,
  decision,
  recovered,
  decisionAt,
  deadline,
  origin,
  began,
  ended,
  pr,
  headSha,
  triggerRunId,
  triggerRunAttempt,
  admittedTriggerRunId,
  admittedTriggerRunAttempt,
  current,
  admittedRunId,
  admittedRunAttempt,
  admittedPublisherSha256,
  ticket,
  goal,
  evidence,
  exportManifestSha256,
  evidenceArtifactName,
  admittedEvidenceArtifactName = "",
  admittedEvidenceArtifactId = "",
  admittedEvidenceArtifactDigest = "",
  extra = {},
}) {
  const out = {
    eligible: "true",
    lane: policy.target.allowed_lane,
    human_required: "false",
    policy_enabled: String(policy.publication.enabled),
    decision,
    decision_at: decisionAt === null || decisionAt === undefined ? "" : String(decisionAt),
    deadline: String(deadline),
    origin: String(origin),
    began: String(began),
    ended: String(ended),
    pr_number: String(pr.number),
    pr_id: String(pr.id),
    pr_head: headSha,
    trigger_run_id: String(triggerRunId),
    trigger_run_attempt: String(triggerRunAttempt),
    admitted_trigger_run_id: String(admittedTriggerRunId),
    admitted_trigger_run_attempt: String(admittedTriggerRunAttempt),
    reverify_run_attempt: String(current.currentRunAttempt),
    admitted_reverify_run_id: String(admittedRunId),
    admitted_reverify_run_attempt: String(admittedRunAttempt),
    publisher_sha256: current.publisher.sha256,
    admitted_publisher_sha256: admittedPublisherSha256,
    ticket_nonce: ticket.nonce,
    protected_goal: goal.sha256,
    private_policy_sha256: policySha256,
    public_policy_sha256: publicPolicySha256,
    opt_in_sha256: optInSha256,
    export_manifest_sha256: exportManifestSha256,
    evidence_artifact_name: evidenceArtifactName,
    admitted_evidence_artifact_name: admittedEvidenceArtifactName,
    admitted_evidence_artifact_id: admittedEvidenceArtifactId === "" ? "" : String(admittedEvidenceArtifactId),
    admitted_evidence_artifact_digest: admittedEvidenceArtifactDigest,
    evidence_json: JSON.stringify(evidence),
  };
  writeOutputs(outputPath, out);
  return {
    eligible: true,
    lane: policy.target.allowed_lane,
    humanRequired: false,
    recovered,
    decision,
    decisionAt,
    deadline,
    origin,
    began,
    ended,
    prNumber: pr.number,
    prId: pr.id,
    prHead: headSha,
    triggerRunId,
    triggerRunAttempt,
    admittedTriggerRunId,
    admittedTriggerRunAttempt,
    reverifyRunId: current.currentRunId,
    reverifyRunAttempt: current.currentRunAttempt,
    admittedRunId,
    admittedRunAttempt,
    publisherSha256: current.publisher.sha256,
    admittedPublisherSha256,
    ticket,
    protectedGoal: goal.sha256,
    privatePolicySha256: policySha256,
    publicPolicySha256,
    optInSha256,
    declaredTarget: policy.target.declared_target,
    epoch: policy.scope.epoch,
    evidence,
    exportManifestSha256,
    evidenceArtifactName,
    ...extra,
  };
}

export async function cmdPrivateReport({
  env = process.env,
  api = null,
  repoFetch = null,
  runCmd = defaultRunCommand,
  verifyReportFn = cmdVerifyReport,
  nowFn = () => Math.floor(Date.now() / 1000),
  pinnedPolicy = PINNED_POLICY,
} = {}) {
  const repoDir = path.resolve(env.GITHUB_WORKSPACE || ".");
  const { policy, policySha256, publicPolicySha256, publicPolicy, epochStartedAt } = loadPrivatePolicy(repoDir, {
    pinnedPolicy,
  });
  const optInInfo = computeOptInDigest({
    policy,
    privatePolicySha256: policySha256,
    publicPolicySha256,
    env,
  });
  await verifyPinnedRepository({ env, policy, repoFetch, deadline: null, nowFn });
  verifyActorEnv(env, policy.controller);

  const client = api ?? createPinnedApiClient({ env, policy, nowFn });
  const current = await verifyCurrentWorkflowRun({ api: client, policy, repoDir, env, runCmd, nowFn });
  const trig = await verifyTriggerWorkflowRun({ api: client, policy, env, deadline: null, rejectNonPr: false });

  if (!trig.isPullRequest) {
    checkRemainingSeconds(current.outerDeadline, { nowEpoch: nowFn(), stage: "private report non-PR" });
    return emitHumanReviewResult({
      outputPath: env.GITHUB_OUTPUT,
      policy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      lane: trig.triggerRun.event === "merge_group" ? "merge_group" : "non_pr",
      deadline: current.outerDeadline,
      trig,
      current,
    });
  }

  const { prNumber, prId } = trig;
  const prState = await verifyPrivatePullRequest({
    api: client,
    policy,
    prNumber,
    prId,
    prHead: trig.headSha,
    expectedBase: null,
    allowMerged: true,
    requireClean: false,
    deadline: null,
  });

  if (prState.alreadyMerged) {
    const recoveryDeadline = createRecoveryGetDeadline(nowFn);
    const recoveryApi = createReadOnlyRecoveryApi(client, recoveryDeadline);
    await verifyEffectiveMainRules({ api: recoveryApi, policy, deadline: recoveryDeadline });
    const { headTree } = await verifyExactOneParentHead({
      api: recoveryApi,
      policy,
      pr: prState.pr,
      baseSha: prState.baseSha,
      headSha: trig.headSha,
      deadline: recoveryDeadline,
    });
    const budget = await computeTrustedOrigin({
      api: recoveryApi,
      policy,
      headSha: trig.headSha,
      triggerRun: trig.triggerRun,
      prNumber: prState.pr.number,
      prId: prState.pr.id,
      nowFn,
      enforceBudget: false,
      recoveryDeadline,
    });
    verifyTriggerEpoch({
      policy,
      epochStartedAt,
      triggerCreatedAt: trig.triggerCreatedAt,
      origin: budget.origin,
    });
    const recovered = await verifyStoredSquashReceipt({
      api: recoveryApi,
      policy,
      privatePolicySha256: policySha256,
      publicPolicy,
      publicPolicySha256,
      pr: prState.pr,
      baseSha: prState.baseSha,
      headSha: trig.headSha,
      headTree,
      squashSha: prState.mergeSha,
      branchTip: prState.branchTip,
      trustedOrigin: budget.origin,
      currentRunId: current.currentRunId,
      currentRunAttempt: current.currentRunAttempt,
      currentPublisher: current.publisher,
      currentTriggerRunId: trig.triggerRunId,
      currentTriggerRunAttempt: trig.triggerRunAttempt,
      deadline: recoveryDeadline,
    });
    assertPolicyAndOptInUnchanged(repoDir, {
      pinnedPolicy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      env,
      requireOptIn: false,
    });
    return emitEligibleResult({
      outputPath: env.GITHUB_OUTPUT,
      policy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      decision: "prior",
      recovered: true,
      decisionAt: recovered.decisionAt,
      deadline: recovered.deadline,
      origin: recovered.origin,
      began: recovered.began,
      ended: recovered.ended,
      pr: prState.pr,
      headSha: trig.headSha,
      triggerRunId: trig.triggerRunId,
      triggerRunAttempt: trig.triggerRunAttempt,
      admittedTriggerRunId: recovered.admittedTriggerRunId,
      admittedTriggerRunAttempt: recovered.admittedTriggerRunAttempt,
      current,
      admittedRunId: recovered.admittedRunId,
      admittedRunAttempt: recovered.admittedRunAttempt,
      admittedPublisherSha256: recovered.admittedPublisher.sha256,
      ticket: recovered.ticket,
      goal: recovered.goal,
      evidence: recovered.evidence,
      exportManifestSha256: recovered.evidenceArtifact.manifest_sha256,
      evidenceArtifactName: recovered.evidenceArtifact.name,
      admittedEvidenceArtifactName: recovered.evidenceArtifact.name,
      admittedEvidenceArtifactId: recovered.evidenceArtifact.id,
      admittedEvidenceArtifactDigest: recovered.evidenceArtifact.digest_sha256,
      extra: {
        squashSha: recovered.squashSha,
        atomicReceiptSha256: recovered.atomicReceiptSha256,
        evidenceArtifact: recovered.evidenceArtifact,
      },
    });
  }

  const budget = await computeTrustedOrigin({
    api: client,
    policy,
    headSha: trig.headSha,
    triggerRun: trig.triggerRun,
    prNumber: prState.pr.number,
    prId: prState.pr.id,
    outerDeadline: current.outerDeadline,
    nowFn,
    enforceBudget: true,
  });
  verifyTriggerEpoch({
    policy,
    epochStartedAt,
    triggerCreatedAt: trig.triggerCreatedAt,
    origin: budget.origin,
  });
  if (policy.publication.enabled) {
    verifyOperatorSetup({ policy, env });
  }
  await verifyEffectiveMainRules({ api: client, policy, deadline: budget.deadline });

  const classifiedLane = classifyFromProtectedBase({
    repoDir,
    baseSha: prState.baseSha,
    workspaceHead: current.workspaceHead,
    prNumber: prState.pr.number,
    headSha: trig.headSha,
    token: env.GH_TOKEN || "",
    serverUrl: env.GITHUB_SERVER_URL || "https://github.com",
    env,
    deadline: budget.deadline,
    runCmd,
    nowFn,
  });
  if (classifiedLane !== policy.target.allowed_lane) {
    checkRemainingSeconds(budget.deadline, { nowEpoch: nowFn(), stage: "framework lane completion" });
    return emitHumanReviewResult({
      outputPath: env.GITHUB_OUTPUT,
      policy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      lane: classifiedLane,
      deadline: budget.deadline,
      trig,
      current,
      pr: prState.pr,
      headSha: trig.headSha,
      baseSha: prState.baseSha,
    });
  }

  const cleanPrState = await verifyPrivatePullRequest({
    api: client,
    policy,
    prNumber,
    prId,
    prHead: trig.headSha,
    expectedBase: current.workspaceHead,
    allowMerged: false,
    requireClean: true,
    deadline: budget.deadline,
  });

  const { headTree } = await verifyExactOneParentHead({
    api: client,
    policy,
    pr: cleanPrState.pr,
    baseSha: cleanPrState.baseSha,
    headSha: trig.headSha,
    deadline: budget.deadline,
  });
  const began = nowFn();
  const ticket = buildPreVerificationTicket({
    policy,
    privatePolicySha256: policySha256,
    publicPolicySha256,
    pr: cleanPrState.pr,
    baseSha: cleanPrState.baseSha,
    headSha: trig.headSha,
    headTree,
    triggerRunId: trig.triggerRunId,
    triggerRunAttempt: trig.triggerRunAttempt,
    origin: budget.origin,
    issued: began,
    expiry: budget.deadline,
  });

  const tmpOutDir = fs.mkdtempSync(path.join(env.RUNNER_TEMP || os.tmpdir(), "evolve-private-report-"));
  const reportOutputFile = path.join(tmpOutDir, "github_output");
  const exportDir =
    env.EVOLVE_EVIDENCE_EXPORT_DIR !== undefined && env.EVOLVE_EVIDENCE_EXPORT_DIR !== ""
      ? env.EVOLVE_EVIDENCE_EXPORT_DIR
      : path.join(tmpOutDir, "evidence");
  try {
    fs.writeFileSync(reportOutputFile, "", { encoding: "utf8", mode: 0o600 });
    const reportResult = await verifyReportFn({
      env: {
        ...env,
        BASE: cleanPrState.baseSha,
        CANDIDATE: cleanPrState.mergeSha,
        PR_HEAD: trig.headSha,
        PR_NUMBER: String(cleanPrState.pr.number),
        PR_ID: String(cleanPrState.pr.id),
        EVENT_NAME: "pull_request",
        GITHUB_RUN_ID: String(trig.triggerRunId),
        DEADLINE: String(budget.deadline),
        GITHUB_OUTPUT: reportOutputFile,
        EVOLVE_EVIDENCE_EXPORT_DIR: exportDir,
      },
      api: client,
      runCmd,
      nowFn,
      evidenceExportDir: exportDir,
    });

    if (reportResult.lane !== policy.target.allowed_lane) {
      return emitHumanReviewResult({
        outputPath: env.GITHUB_OUTPUT,
        policy,
        policySha256,
        publicPolicySha256,
        optInSha256: optInInfo.sha256,
        lane: reportResult.lane,
        deadline: reportResult.deadline,
        trig,
        current,
        pr: cleanPrState.pr,
        headSha: trig.headSha,
        baseSha: cleanPrState.baseSha,
        ticket,
      });
    }

    requireCondition(
      reportResult.deadline === budget.deadline,
      `Inner report deadline (${reportResult.deadline}) does not match trusted deadline (${budget.deadline})`,
    );

    const ev = parseEvidenceObject(reportResult.evidence, {
      headSha: trig.headSha,
      publicPolicySha256,
      baseSha: cleanPrState.baseSha,
      headTree,
    });
    requireCondition(
      hex64(ev.policy_sha256, "report policy_sha256") === publicPolicySha256,
      "Report public policy digest mismatch",
    );
    const verifiedExport = verifyExportBundle(reportResult.export, ev, {
      repoDir,
      expectedExportDir: exportDir,
    });

    verifyGitOneParentCommit(repoDir, "refs/verified/head", cleanPrState.baseSha, headTree, runCmd, {
      deadline: budget.deadline,
      timeoutMs: 15000,
      nowFn,
    });

    const ended = nowFn();
    requireCondition(ended >= began, "Clock regressed during re-verification");
    checkRemainingSeconds(budget.deadline, { nowEpoch: ended, stage: "reverify completion" });
    assertPolicyAndOptInUnchanged(repoDir, {
      pinnedPolicy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      env,
      requireOptIn: true,
    });

    const goal = computeProtectedGoal({
      policy,
      privatePolicySha256: policySha256,
      publicPolicy,
      publicPolicySha256,
      evidence: ev,
    });
    const evidenceArtifactName = buildEvidenceArtifactName({
      runId: current.currentRunId,
      runAttempt: current.currentRunAttempt,
      ticketNonce: ticket.nonce,
    });
    return emitEligibleResult({
      outputPath: env.GITHUB_OUTPUT,
      policy,
      policySha256,
      publicPolicySha256,
      optInSha256: optInInfo.sha256,
      decision: "write",
      recovered: false,
      decisionAt: null,
      deadline: budget.deadline,
      origin: budget.origin,
      began,
      ended,
      pr: cleanPrState.pr,
      headSha: trig.headSha,
      triggerRunId: trig.triggerRunId,
      triggerRunAttempt: trig.triggerRunAttempt,
      admittedTriggerRunId: trig.triggerRunId,
      admittedTriggerRunAttempt: trig.triggerRunAttempt,
      current,
      admittedRunId: current.currentRunId,
      admittedRunAttempt: current.currentRunAttempt,
      admittedPublisherSha256: current.publisher.sha256,
      ticket,
      goal,
      evidence: ev,
      exportManifestSha256: verifiedExport.manifestSha256,
      evidenceArtifactName,
    });
  } finally {
    fs.rmSync(tmpOutDir, { recursive: true, force: true });
  }
}

export async function main() {
  const result = await cmdPrivateReport();
  process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(err?.stack || err?.message || String(err));
    process.exit(1);
  });
}
