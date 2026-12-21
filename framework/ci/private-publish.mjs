import path from "node:path";
import { pathToFileURL } from "node:url";
import {
  defaultRunCommand,
  oid,
  positiveInt,
  requireCondition,
} from "./verify-common.mjs";
import { checkRemainingSeconds } from "./verify-budget.mjs";
import { runGit } from "./verify-git.mjs";
import { hex64 } from "./verify-evidence.mjs";
import { PINNED_POLICY, loadPrivatePolicy } from "./private-policy.mjs";
import {
  computeTrustedOrigin,
  createPinnedApiClient,
  createReadOnlyRecoveryApi,
  createRecoveryGetDeadline,
  verifyActorEnv,
  verifyCurrentWorkflowRun,
  verifyEffectiveMainRules,
  verifyEvidenceArtifact,
  verifyExactOneParentHead,
  verifyOperatorSetup,
  verifyPinnedRepository,
  verifyPrivatePullRequest,
  verifyTriggerEpoch,
  verifyTriggerWorkflowRun,
} from "./private-github.mjs";
import {
  buildAtomicReceipt,
  buildEvidenceArtifactName,
  buildPreVerificationTicket,
  buildPublisherIdentity,
  computeOptInDigest,
  computeProtectedGoal,
  normalizeArtifactDigest,
  parseEvidenceObject,
} from "./private-receipt.mjs";
import {
  executeControlledSquash,
  verifyStoredSquashReceipt,
} from "./private-recovery.mjs";

function parseEvidenceFromEnv(env, { headSha, publicPolicySha256 }) {
  const raw = env.REVERIFY_EVIDENCE_JSON;
  requireCondition(typeof raw === "string" && raw.length > 0, "Missing read-only re-verification evidence");
  return parseEvidenceObject(JSON.parse(raw), { headSha, publicPolicySha256 });
}

export async function cmdPrivatePublish({
  env = process.env,
  api = null,
  repoFetch = null,
  runCmd = defaultRunCommand,
  nowFn = () => Math.floor(Date.now() / 1000),
  pinnedPolicy = PINNED_POLICY,
} = {}) {
  const repoDir = path.resolve(env.GITHUB_WORKSPACE || ".");
  const { policy, policySha256, publicPolicySha256, publicPolicy, epochStartedAt } = loadPrivatePolicy(repoDir, {
    pinnedPolicy,
  });
  await verifyPinnedRepository({ env, policy, repoFetch, deadline: null, nowFn });

  if (!policy.publication.enabled) {
    return {
      published: false,
      blocked: true,
      code: "OWNER_BLOCKER_POLICY_DISABLED",
      reason: "Private autonomous publication is disabled by protected local policy (framework/ci/private-policy.json).",
      privatePolicySha256: policySha256,
    };
  }

  const setup = verifyOperatorSetup({ policy, env });
  const optInInfo = computeOptInDigest({
    policy,
    privatePolicySha256: policySha256,
    publicPolicySha256,
    env,
  });
  verifyActorEnv(env, policy.controller);
  const client = api ?? createPinnedApiClient({ env, policy, nowFn });
  const current = await verifyCurrentWorkflowRun({ api: client, policy, repoDir, env, runCmd, nowFn });

  const reverifyRunAttempt = positiveInt(env.REVERIFY_RUN_ATTEMPT, "REVERIFY_RUN_ATTEMPT");
  requireCondition(
    reverifyRunAttempt <= current.currentRunAttempt,
    "Re-verification run attempt exceeds current workflow_run attempt",
  );
  const expectedReverifyPublisher = buildPublisherIdentity({
    policy,
    runId: current.currentRunId,
    runAttempt: reverifyRunAttempt,
    headSha: current.workspaceHead,
  });
  requireCondition(
    hex64(env.REVERIFY_PUBLISHER_SHA256, "REVERIFY_PUBLISHER_SHA256") === expectedReverifyPublisher.sha256,
    "Re-verification publisher identity mismatch",
  );

  const trig = await verifyTriggerWorkflowRun({ api: client, policy, env, deadline: null, rejectNonPr: true });
  const prNumber = positiveInt(env.PR_NUMBER, "PR_NUMBER");
  const prId = positiveInt(env.PR_ID, "PR_ID");
  const prHead = oid(env.PR_HEAD, "PR_HEAD");
  requireCondition(prHead === trig.headSha, "PR head SHA mismatch against trigger workflow run");
  requireCondition(
    trig.prNumber === prNumber && trig.prId === prId,
    "Trigger workflow run PR association mismatch",
  );

  requireCondition(
    hex64(env.REVERIFY_PRIVATE_POLICY_SHA256, "REVERIFY_PRIVATE_POLICY_SHA256") === policySha256,
    "Private policy digest changed between re-verification and publication",
  );
  requireCondition(
    hex64(env.REVERIFY_PUBLIC_POLICY_SHA256, "REVERIFY_PUBLIC_POLICY_SHA256") === publicPolicySha256,
    "Public policy digest changed between re-verification and publication",
  );
  requireCondition(
    hex64(env.REVERIFY_OPT_IN_SHA256, "REVERIFY_OPT_IN_SHA256") === optInInfo.sha256,
    "Opt-in or policy configuration changed between re-verification and publication",
  );
  const reverifyDecision = env.REVERIFY_DECISION;
  requireCondition(
    reverifyDecision === "write" || reverifyDecision === "prior",
    `Unsupported reverify decision: '${reverifyDecision}'`,
  );

  const evidence = parseEvidenceFromEnv(env, { headSha: trig.headSha, publicPolicySha256 });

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
  requireCondition(
    prState.baseSha === evidence.base,
    "Pull request base SHA does not match re-verified evidence",
  );

  if (!prState.alreadyMerged) {
    requireCondition(
      reverifyRunAttempt === current.currentRunAttempt,
      "Re-verification run attempt mismatch against current workflow_run",
    );
    requireCondition(reverifyDecision === "write", "Re-verification reported prior recovery for unmerged pull request");
    checkRemainingSeconds(current.outerDeadline, { nowEpoch: nowFn(), stage: "private publish start" });
  }

  const recoveryDeadline = prState.alreadyMerged ? createRecoveryGetDeadline(nowFn) : null;
  const opApi = prState.alreadyMerged ? createReadOnlyRecoveryApi(client, recoveryDeadline) : client;
  const budget = await computeTrustedOrigin({
    api: opApi,
    policy,
    headSha: trig.headSha,
    triggerRun: trig.triggerRun,
    prNumber,
    prId,
    outerDeadline: prState.alreadyMerged ? null : current.outerDeadline,
    nowFn,
    enforceBudget: !prState.alreadyMerged,
    recoveryDeadline,
  });
  verifyTriggerEpoch({
    policy,
    epochStartedAt,
    triggerCreatedAt: trig.triggerCreatedAt,
    origin: budget.origin,
  });

  const envOrigin = positiveInt(env.REVERIFY_ORIGIN, "REVERIFY_ORIGIN");
  requireCondition(
    envOrigin === budget.origin,
    "Re-verification origin mismatch against trusted workflow origin",
  );
  const envDeadline = positiveInt(env.REVERIFY_DEADLINE, "REVERIFY_DEADLINE");
  if (!prState.alreadyMerged) {
    requireCondition(
      envDeadline === budget.deadline,
      "Re-verification deadline mismatch against trusted 600s origin",
    );
  } else {
    requireCondition(
      envDeadline <= budget.origin + policy.budget_seconds,
      "Re-verification deadline exceeds trusted 600s budget",
    );
  }
  const began = positiveInt(env.REVERIFY_BEGAN, "REVERIFY_BEGAN");
  const ended = positiveInt(env.REVERIFY_ENDED, "REVERIFY_ENDED");
  requireCondition(
    began >= budget.origin && began <= ended && ended < envDeadline,
    "Re-verification timestamps fall outside trusted 600s budget window",
  );

  const opDeadline = prState.alreadyMerged ? recoveryDeadline : budget.deadline;
  if (!prState.alreadyMerged) {
    await verifyPrivatePullRequest({
      api: client,
      policy,
      prNumber,
      prId,
      prHead: trig.headSha,
      expectedBase: current.workspaceHead,
      allowMerged: false,
      requireClean: true,
      deadline: opDeadline,
    });
  }
  const mainRules = await verifyEffectiveMainRules({
    api: opApi,
    policy,
    deadline: opDeadline,
  });
  await verifyExactOneParentHead({
    api: opApi,
    policy,
    pr: prState.pr,
    baseSha: prState.baseSha,
    headSha: trig.headSha,
    headTree: evidence.head_tree,
    deadline: opDeadline,
  });

  const admittedTriggerRunId = positiveInt(env.REVERIFY_ADMITTED_TRIGGER_RUN_ID, "REVERIFY_ADMITTED_TRIGGER_RUN_ID");
  const admittedTriggerRunAttempt = positiveInt(
    env.REVERIFY_ADMITTED_TRIGGER_RUN_ATTEMPT,
    "REVERIFY_ADMITTED_TRIGGER_RUN_ATTEMPT",
  );
  const admittedRunId = positiveInt(env.REVERIFY_ADMITTED_RUN_ID, "REVERIFY_ADMITTED_RUN_ID");
  const admittedRunAttempt = positiveInt(env.REVERIFY_ADMITTED_RUN_ATTEMPT, "REVERIFY_ADMITTED_RUN_ATTEMPT");
  if (!prState.alreadyMerged || reverifyDecision === "write") {
    const expectedAttempt = prState.alreadyMerged ? reverifyRunAttempt : current.currentRunAttempt;
    requireCondition(
      admittedRunId === current.currentRunId && admittedRunAttempt === expectedAttempt,
      "Admitted reverify run/attempt mismatch",
    );
    requireCondition(
      admittedTriggerRunId === trig.triggerRunId && admittedTriggerRunAttempt === trig.triggerRunAttempt,
      "Admitted trigger run/attempt mismatch",
    );
  }

  const admittedPublisher = buildPublisherIdentity({
    policy,
    runId: admittedRunId,
    runAttempt: admittedRunAttempt,
    headSha: prState.baseSha,
  });
  requireCondition(
    hex64(env.REVERIFY_ADMITTED_PUBLISHER_SHA256, "REVERIFY_ADMITTED_PUBLISHER_SHA256") === admittedPublisher.sha256,
    "Admitted publisher identity mismatch",
  );
  if (!prState.alreadyMerged) {
    requireCondition(
      admittedPublisher.sha256 === current.publisher.sha256,
      "Publisher head mismatch on active publication",
    );
  }

  const goal = computeProtectedGoal({
    policy,
    privatePolicySha256: policySha256,
    publicPolicy,
    publicPolicySha256,
    evidence,
  });
  requireCondition(
    hex64(env.REVERIFY_PROTECTED_GOAL, "REVERIFY_PROTECTED_GOAL") === goal.sha256,
    "Protected goal digest mismatch",
  );
  const exportManifestSha256 = hex64(env.REVERIFY_EXPORT_MANIFEST_SHA256, "REVERIFY_EXPORT_MANIFEST_SHA256");

  if (prState.alreadyMerged) {
    const recovered = await verifyStoredSquashReceipt({
      api: opApi,
      policy,
      privatePolicySha256: policySha256,
      publicPolicy,
      publicPolicySha256,
      pr: prState.pr,
      baseSha: prState.baseSha,
      headSha: trig.headSha,
      headTree: evidence.head_tree,
      squashSha: prState.mergeSha,
      branchTip: prState.branchTip,
      trustedOrigin: envOrigin,
      currentRunId: current.currentRunId,
      currentRunAttempt: current.currentRunAttempt,
      currentPublisher: current.publisher,
      currentTriggerRunId: trig.triggerRunId,
      currentTriggerRunAttempt: trig.triggerRunAttempt,
      deadline: recoveryDeadline,
    });
    requireCondition(
      hex64(env.REVERIFY_TICKET_NONCE, "REVERIFY_TICKET_NONCE") === recovered.ticket.nonce &&
        recovered.ticket.issued === began &&
        recovered.ticket.expiry === envDeadline &&
        recovered.ended === ended &&
        recovered.admittedRunId === admittedRunId &&
        recovered.admittedRunAttempt === admittedRunAttempt &&
        recovered.admittedTriggerRunId === admittedTriggerRunId &&
        recovered.admittedTriggerRunAttempt === admittedTriggerRunAttempt &&
        recovered.admittedPublisher.sha256 === admittedPublisher.sha256 &&
        recovered.evidenceArtifact.manifest_sha256 === exportManifestSha256 &&
        Object.keys(evidence).every((k) => recovered.evidence[k] === evidence[k]),
      "Stored atomic receipt mismatch against re-verification outputs",
    );
    if (reverifyDecision === "prior") {
      requireCondition(
        env.REVERIFY_EVIDENCE_ARTIFACT_NAME === recovered.evidenceArtifact.name &&
          env.REVERIFY_ADMITTED_EVIDENCE_ARTIFACT_NAME === recovered.evidenceArtifact.name &&
          positiveInt(env.REVERIFY_ADMITTED_EVIDENCE_ARTIFACT_ID, "REVERIFY_ADMITTED_EVIDENCE_ARTIFACT_ID") ===
            recovered.evidenceArtifact.id &&
          normalizeArtifactDigest(
            env.REVERIFY_ADMITTED_EVIDENCE_ARTIFACT_DIGEST,
            "REVERIFY_ADMITTED_EVIDENCE_ARTIFACT_DIGEST",
          ) === recovered.evidenceArtifact.digest_sha256,
        "Stored evidence artifact mismatch against re-verification outputs",
      );
    } else {
      requireCondition(
        env.REVERIFY_EVIDENCE_ARTIFACT_NAME === recovered.evidenceArtifact.name &&
          positiveInt(env.REVERIFY_EVIDENCE_ARTIFACT_ID, "REVERIFY_EVIDENCE_ARTIFACT_ID") ===
            recovered.evidenceArtifact.id &&
          normalizeArtifactDigest(env.REVERIFY_EVIDENCE_ARTIFACT_DIGEST, "REVERIFY_EVIDENCE_ARTIFACT_DIGEST") ===
            recovered.evidenceArtifact.digest_sha256,
        "Stored evidence artifact mismatch against re-verification outputs",
      );
    }
    if (env.REVERIFY_DECISION_AT !== undefined && env.REVERIFY_DECISION_AT !== "") {
      requireCondition(
        positiveInt(env.REVERIFY_DECISION_AT, "REVERIFY_DECISION_AT") === recovered.decisionAt,
        "Stored decision timestamp mismatch against re-verification output",
      );
    }
    return {
      published: true,
      blocked: false,
      changed: false,
      recovered: true,
      decision: "prior",
      decisionAt: recovered.decisionAt,
      prNumber: prState.pr.number,
      prId: prState.pr.id,
      base: prState.baseSha,
      head: trig.headSha,
      tree: evidence.head_tree,
      squashSha: recovered.squashSha,
      branchTip: recovered.branchTip,
      deadline: envDeadline,
      ticketNonce: recovered.ticket.nonce,
      protectedGoal: goal.sha256,
      reverifyRunId: current.currentRunId,
      reverifyRunAttempt: current.currentRunAttempt,
      publisherSha256: current.publisher.sha256,
      atomicReceiptSha256: recovered.atomicReceiptSha256,
      privatePolicySha256: policySha256,
      evidenceMember: evidence.member,
      evidenceArtifact: recovered.evidenceArtifact,
      setup,
      rulesetId: mainRules.rulesetId,
    };
  }

  const ticket = buildPreVerificationTicket({
    policy,
    privatePolicySha256: policySha256,
    publicPolicySha256,
    pr: prState.pr,
    baseSha: prState.baseSha,
    headSha: trig.headSha,
    headTree: evidence.head_tree,
    triggerRunId: admittedTriggerRunId,
    triggerRunAttempt: admittedTriggerRunAttempt,
    origin: envOrigin,
    issued: began,
    expiry: envDeadline,
  });
  requireCondition(
    hex64(env.REVERIFY_TICKET_NONCE, "REVERIFY_TICKET_NONCE") === ticket.nonce,
    "Pre-verification ticket mismatch",
  );
  const expectedArtifactName = buildEvidenceArtifactName({
    runId: admittedRunId,
    runAttempt: admittedRunAttempt,
    ticketNonce: ticket.nonce,
  });
  requireCondition(
    env.REVERIFY_EVIDENCE_ARTIFACT_NAME === expectedArtifactName,
    "Evidence artifact name mismatch",
  );
  const verifiedArtifact = await verifyEvidenceArtifact({
    api: client,
    policy,
    artifactId: env.REVERIFY_EVIDENCE_ARTIFACT_ID,
    artifactName: expectedArtifactName,
    artifactDigest: env.REVERIFY_EVIDENCE_ARTIFACT_DIGEST,
    expectedRunId: current.currentRunId,
    expectedHeadSha: current.workspaceHead,
    deadline: budget.deadline,
  });
  const evidenceArtifact = {
    id: verifiedArtifact.id,
    name: verifiedArtifact.name,
    digest_sha256: verifiedArtifact.digest_sha256,
    manifest_sha256: exportManifestSha256,
  };

  requireCondition(
    prState.baseSha === current.workspaceHead,
    "Checked out default branch does not match pull request base SHA",
  );
  const workspaceTree = oid(
    runGit(repoDir, ["rev-parse", `${current.workspaceHead}^{tree}`], runCmd, {
      deadline: budget.deadline,
      timeoutMs: 15000,
      nowFn,
    }).trim(),
    "workspace tree",
  );
  requireCondition(
    workspaceTree === evidence.base_tree,
    "Checked out default-branch tree does not match re-verified base tree",
  );

  const preDecisionPolicy = loadPrivatePolicy(repoDir, { pinnedPolicy });
  requireCondition(
    preDecisionPolicy.policySha256 === policySha256 &&
      preDecisionPolicy.publicPolicySha256 === publicPolicySha256,
    "Policy changed before publication decision",
  );
  verifyOperatorSetup({ policy: preDecisionPolicy.policy, env });
  requireCondition(
    computeOptInDigest({
      policy: preDecisionPolicy.policy,
      privatePolicySha256: preDecisionPolicy.policySha256,
      publicPolicySha256: preDecisionPolicy.publicPolicySha256,
      env,
    }).sha256 === optInInfo.sha256,
    "Opt-in changed before publication decision",
  );

  const decisionAt = nowFn();
  requireCondition(decisionAt >= ended, "Publication decision timestamp precedes re-verification completion");
  checkRemainingSeconds(budget.deadline, { nowEpoch: decisionAt, minSeconds: 1, stage: "publication decision" });

  const receiptInfo = buildAtomicReceipt({
    policy,
    privatePolicySha256: policySha256,
    publicPolicy,
    publicPolicySha256,
    pr: prState.pr,
    baseSha: prState.baseSha,
    headSha: trig.headSha,
    baseTree: evidence.base_tree,
    headTree: evidence.head_tree,
    triggerRunId: admittedTriggerRunId,
    triggerRunAttempt: admittedTriggerRunAttempt,
    origin: envOrigin,
    deadline: envDeadline,
    began,
    ended,
    decisionAt,
    publisher: admittedPublisher,
    reverifyRunId: admittedRunId,
    reverifyRunAttempt: admittedRunAttempt,
    ticket,
    goal,
    evidence,
    evidenceArtifact,
  });

  const squashResult = await executeControlledSquash({
    api: client,
    policy,
    pr: prState.pr,
    baseSha: prState.baseSha,
    headSha: trig.headSha,
    headTree: evidence.head_tree,
    receiptInfo,
    deadline: budget.deadline,
    nowFn,
  });

  return {
    published: true,
    blocked: false,
    changed: squashResult.changed,
    recovered: squashResult.recovered,
    decision: squashResult.recovered ? "prior" : "write",
    decisionAt,
    prNumber: prState.pr.number,
    prId: prState.pr.id,
    base: prState.baseSha,
    head: trig.headSha,
    tree: evidence.head_tree,
    squashSha: squashResult.squashSha,
    branchTip: squashResult.branchTip,
    deadline: budget.deadline,
    ticketNonce: receiptInfo.ticketNonce,
    protectedGoal: goal.sha256,
    reverifyRunId: current.currentRunId,
    reverifyRunAttempt: current.currentRunAttempt,
    publisherSha256: current.publisher.sha256,
    atomicReceiptSha256: squashResult.atomicReceiptSha256,
    privatePolicySha256: policySha256,
    evidenceMember: evidence.member,
    evidenceArtifact,
    setup,
    rulesetId: mainRules.rulesetId,
  };
}

export async function main() {
  const result = await cmdPrivatePublish();
  process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
  if (result.blocked || !result.published) {
    process.stderr.write(`${result.reason}\n`);
    process.exit(1);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(err?.stack || err?.message || String(err));
    process.exit(1);
  });
}
