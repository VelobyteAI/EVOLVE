import { checkRemainingSeconds } from "./verify-budget.mjs";
import { oid, positiveInt, requireCondition } from "./verify-common.mjs";
import { isObj } from "./verify-evidence.mjs";
import { parseEpochStartedAt } from "./private-policy.mjs";
import {
  fetchAndVerifyPublisherRunAttempt,
  fetchAndVerifyTriggerRunAttempt,
  verifyMergingPrincipal,
  verifyTriggerEpoch,
} from "./private-github.mjs";
import {
  assertNotControllerPrincipal,
  buildAtomicReceipt,
  buildPreVerificationTicket,
  buildProtectedScope,
  buildPublisherIdentity,
  computeProtectedGoal,
  hexEqual,
  parseAtomicReceiptFromCommitMessage,
  parseEvidenceObject,
  validateEvidenceArtifactRecord,
} from "./private-receipt.mjs";

async function verifySquashCommitAndExtractReceipt({
  api,
  policy,
  prNumber,
  prId,
  baseSha,
  headTree,
  squashSha,
  branchTip,
  deadline = null,
}) {
  const validSquash = oid(squashSha, "squash commit SHA");
  const validTip = oid(branchTip, "branch tip SHA");
  const commit = await api.get(`commits/${validSquash}`, { deadline });
  requireCondition(isObj(commit), `Missing squash commit ${validSquash}`);
  requireCondition(oid(commit.sha, "commit.sha") === validSquash, "Squash commit SHA mismatch");
  requireCondition(
    Array.isArray(commit.parents) &&
      commit.parents.length === 1 &&
      oid(commit.parents[0]?.sha, "squash parent SHA") === baseSha,
    `Durable squash commit ${validSquash} must have exact single parent ${baseSha}`,
  );
  requireCondition(
    oid(commit.commit?.tree?.sha, "squash tree SHA") === headTree,
    `Durable squash commit ${validSquash} tree mismatch`,
  );

  const extracted = parseAtomicReceiptFromCommitMessage(commit.commit?.message);

  if (validTip !== validSquash) {
    const cmp = await api.get(`compare/${validSquash}...${validTip}`, { deadline });
    requireCondition(
      isObj(cmp) && (cmp.status === "ahead" || cmp.status === "identical") && cmp.behind_by === 0,
      `Durable squash commit ${validSquash} is not an ancestor of '${policy.controls.protected_branch}' tip ${validTip}`,
    );
  }

  const prAfter = await api.get(`pulls/${prNumber}`, { deadline });
  requireCondition(isObj(prAfter), `Missing pull request #${prNumber} after squash`);
  requireCondition(
    prAfter.number === prNumber && prAfter.id === prId,
    "Pull request identity mismatch on durable verification",
  );
  requireCondition(prAfter.merged === true, `Pull request #${prNumber} is not marked merged`);
  requireCondition(
    oid(prAfter.merge_commit_sha, "PR merge_commit_sha") === validSquash,
    `Pull request #${prNumber} merge_commit_sha mismatch`,
  );
  verifyMergingPrincipal(prAfter, policy);

  return { squashSha: validSquash, branchTip: validTip, extracted, prAfter };
}

export async function verifyDurableSquashCommit({
  api,
  policy,
  prNumber,
  prId,
  baseSha,
  headTree,
  squashSha,
  branchTip,
  expectedAtomicReceiptJson,
  expectedAtomicReceiptSha256,
  deadline = null,
}) {
  const verified = await verifySquashCommitAndExtractReceipt({
    api,
    policy,
    prNumber,
    prId,
    baseSha,
    headTree,
    squashSha,
    branchTip,
    deadline,
  });
  requireCondition(
    hexEqual(verified.extracted.sha256, expectedAtomicReceiptSha256) &&
      verified.extracted.rawJson === expectedAtomicReceiptJson,
    "Durable squash commit atomic receipt mismatch",
  );
  return {
    squashSha: verified.squashSha,
    branchTip: verified.branchTip,
    atomicReceiptSha256: verified.extracted.sha256,
  };
}

export async function verifyStoredSquashReceipt({
  api,
  policy,
  privatePolicySha256,
  publicPolicy,
  publicPolicySha256,
  pr,
  baseSha,
  headSha,
  headTree,
  squashSha,
  branchTip,
  trustedOrigin,
  currentRunId,
  currentRunAttempt,
  currentPublisher,
  currentTriggerRunId = null,
  currentTriggerRunAttempt = null,
  deadline = null,
}) {
  const verified = await verifySquashCommitAndExtractReceipt({
    api,
    policy,
    prNumber: pr.number,
    prId: pr.id,
    baseSha,
    headTree,
    squashSha,
    branchTip,
    deadline,
  });
  const parsed = verified.extracted.parsed;
  requireCondition(
    isObj(parsed.scope) &&
      isObj(parsed.subject) &&
      isObj(parsed.evidence) &&
      isObj(parsed.budget) &&
      isObj(parsed.issuance) &&
      isObj(parsed.verification) &&
      isObj(parsed.decision) &&
      isObj(parsed.assumptions) &&
      isObj(parsed.reverify) &&
      isObj(parsed.publisher) &&
      isObj(parsed.goal) &&
      isObj(parsed.goal.workload),
    "Stored atomic receipt missing required sections",
  );

  const expectedScope = buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 });
  for (const [k, v] of Object.entries(expectedScope)) {
    requireCondition(parsed.scope[k] === v, `Stored atomic receipt scope.${k} mismatch`);
  }

  const evidence = parseEvidenceObject(
    {
      base: parsed.subject.base,
      head: parsed.subject.head,
      base_tree: parsed.subject.base_tree,
      head_tree: parsed.subject.head_tree,
      prior_generation: parsed.evidence.prior_generation,
      generation: parsed.evidence.generation,
      prior_snapshot: parsed.evidence.prior_snapshot,
      snapshot: parsed.evidence.snapshot,
      member: parsed.evidence.member,
      law: parsed.evidence.law,
      proof: parsed.evidence.proof,
      artifact: parsed.evidence.artifact,
      requires_key: parsed.evidence.requires_key,
      subject_sha256: parsed.evidence.subject_sha256,
      receipt_sha256: parsed.evidence.receipt_sha256,
      observation_sha256: parsed.evidence.observation_sha256,
      measurement_sha256: parsed.evidence.measurement_sha256,
      package_sha256: parsed.evidence.package_sha256,
      target_sha256: parsed.goal.workload.target_sha256,
      proof_manifest_sha256: parsed.evidence.proof_manifest_sha256,
      policy_sha256: parsed.scope.public_policy_sha256,
    },
    { headSha, publicPolicySha256, baseSha, headTree },
  );

  const storedOrigin = positiveInt(parsed.budget.origin, "stored budget.origin");
  const storedDeadline = positiveInt(parsed.budget.deadline, "stored budget.deadline");
  const began = positiveInt(parsed.issuance.issued, "stored issuance.issued");
  const verificationBegan = positiveInt(parsed.verification.began, "stored verification.began");
  const ended = positiveInt(parsed.verification.ended, "stored verification.ended");
  const decisionAt = positiveInt(parsed.decision.at, "stored decision.at");
  requireCondition(verificationBegan === began, "Stored verification.began mismatch against issuance.issued");
  requireCondition(parsed.decision.kind === "write", "Stored atomic receipt decision must be 'write'");
  requireCondition(storedOrigin === positiveInt(trustedOrigin, "trustedOrigin"), "Stored budget origin mismatch");
  requireCondition(
    positiveInt(parsed.issuance.expiry, "stored issuance.expiry") === storedDeadline,
    "Stored issuance expiry mismatch against budget deadline",
  );
  requireCondition(
    storedDeadline <= storedOrigin + policy.budget_seconds &&
      began >= storedOrigin &&
      began <= ended &&
      ended <= decisionAt &&
      decisionAt < storedDeadline,
    "Stored atomic receipt timestamps fall outside trusted budget window",
  );
  const epochStartedAt = parseEpochStartedAt(policy);
  verifyTriggerEpoch({
    policy,
    epochStartedAt,
    triggerCreatedAt: storedOrigin,
    origin: storedOrigin,
  });

  const prAuthor = assertNotControllerPrincipal(pr.user, policy.controller, "pr.user");
  const storedAuthor = assertNotControllerPrincipal(
    { id: parsed.subject.author_id, login: parsed.subject.author, type: parsed.subject.author_type },
    policy.controller,
    "stored subject author",
  );
  requireCondition(storedAuthor.id === prAuthor.id, "Stored atomic receipt author ID mismatch");
  requireCondition(storedAuthor.type === prAuthor.type, "Stored atomic receipt author type mismatch");

  const admittedRunId = positiveInt(parsed.reverify.run_id, "stored reverify.run_id");
  const admittedRunAttempt = positiveInt(parsed.reverify.run_attempt, "stored reverify.run_attempt");
  const admittedPublisher = buildPublisherIdentity({
    policy,
    runId: parsed.publisher.run_id,
    runAttempt: parsed.publisher.run_attempt,
    headSha: baseSha,
  });
  requireCondition(
    admittedPublisher.run_id === admittedRunId && admittedPublisher.run_attempt === admittedRunAttempt,
    "Stored atomic receipt publisher/reverify run mismatch",
  );
  if (currentRunId === admittedRunId && currentRunAttempt === admittedRunAttempt) {
    requireCondition(
      hexEqual(currentPublisher.sha256, admittedPublisher.sha256),
      "Stored atomic receipt publisher identity mismatch on same run",
    );
  } else {
    await fetchAndVerifyPublisherRunAttempt({
      api,
      policy,
      runId: admittedRunId,
      runAttempt: admittedRunAttempt,
      expectedHeadSha: baseSha,
      deadline,
    });
  }

  const admittedTriggerRunId = positiveInt(parsed.subject.trigger_run_id, "stored trigger_run_id");
  const admittedTriggerRunAttempt = positiveInt(parsed.subject.trigger_run_attempt, "stored trigger_run_attempt");
  if (currentTriggerRunId !== admittedTriggerRunId || currentTriggerRunAttempt !== admittedTriggerRunAttempt) {
    const fetchedTrigger = await fetchAndVerifyTriggerRunAttempt({
      api,
      policy,
      triggerRunId: admittedTriggerRunId,
      triggerRunAttempt: admittedTriggerRunAttempt,
      rejectNonPr: true,
      expectedHeadSha: headSha,
      prNumber: pr.number,
      prId: pr.id,
      deadline,
    });
    verifyTriggerEpoch({
      policy,
      epochStartedAt,
      triggerCreatedAt: fetchedTrigger.triggerCreatedAt,
      origin: storedOrigin,
    });
  }

  const ticket = buildPreVerificationTicket({
    policy,
    privatePolicySha256,
    publicPolicySha256,
    pr,
    authorLogin: storedAuthor.login,
    baseSha,
    headSha,
    headTree,
    triggerRunId: admittedTriggerRunId,
    triggerRunAttempt: admittedTriggerRunAttempt,
    origin: storedOrigin,
    issued: began,
    expiry: storedDeadline,
  });
  requireCondition(
    hexEqual(parsed.issuance.nonce, ticket.nonce) && hexEqual(parsed.issuance.subject_sha256, ticket.subjectSha256),
    "Stored atomic receipt ticket issuance mismatch",
  );

  const goal = computeProtectedGoal({
    policy,
    privatePolicySha256,
    publicPolicy,
    publicPolicySha256,
    evidence,
  });
  requireCondition(hexEqual(parsed.goal.sha256, goal.sha256), "Stored atomic receipt protected goal mismatch");

  const evidenceArtifact = validateEvidenceArtifactRecord(parsed.decision.evidence_artifact, {
    runId: admittedRunId,
    runAttempt: admittedRunAttempt,
    ticketNonce: ticket.nonce,
    label: "stored decision.evidence_artifact",
  });

  const expected = buildAtomicReceipt({
    policy,
    privatePolicySha256,
    publicPolicy,
    publicPolicySha256,
    pr,
    authorLogin: storedAuthor.login,
    baseSha,
    headSha,
    baseTree: evidence.base_tree,
    headTree,
    triggerRunId: admittedTriggerRunId,
    triggerRunAttempt: admittedTriggerRunAttempt,
    origin: storedOrigin,
    deadline: storedDeadline,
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
  requireCondition(
    hexEqual(verified.extracted.sha256, expected.sha256) && verified.extracted.rawJson === expected.json,
    "Stored atomic receipt binding verification failed",
  );

  return {
    squashSha: verified.squashSha,
    branchTip: verified.branchTip,
    atomicReceiptSha256: verified.extracted.sha256,
    receipt: parsed,
    evidence,
    evidenceArtifact,
    ticket,
    goal,
    origin: storedOrigin,
    began,
    ended,
    decisionAt,
    deadline: storedDeadline,
    admittedPublisher,
    admittedRunId,
    admittedRunAttempt,
    admittedTriggerRunId,
    admittedTriggerRunAttempt,
  };
}

export async function executeControlledSquash({
  api,
  policy,
  pr,
  baseSha,
  headSha,
  headTree,
  receiptInfo,
  deadline,
  nowFn = () => Math.floor(Date.now() / 1000),
}) {
  checkRemainingSeconds(deadline, { nowEpoch: nowFn(), minSeconds: 1, stage: "pre-squash merge" });
  let mergeRes;
  let putError = null;
  try {
    mergeRes = await api.put(
      `pulls/${pr.number}/merge`,
      {
        commit_title: receiptInfo.commitTitle,
        commit_message: receiptInfo.commitMessage,
        sha: headSha,
        merge_method: policy.controls.allowed_merge_method,
      },
      { deadline },
    );
  } catch (err) {
    putError = err;
  }

  if (putError) {
    checkRemainingSeconds(deadline, { nowEpoch: nowFn(), minSeconds: 1, stage: "ambiguous squash recovery" });
    let prAfter;
    let branchAfter;
    try {
      prAfter = await api.get(`pulls/${pr.number}`, { deadline });
      branchAfter = await api.get(`branches/${policy.controls.protected_branch}`, { deadline });
    } catch {
      throw putError;
    }
    if (isObj(prAfter) && prAfter.merged === true && prAfter.merge_commit_sha && isObj(branchAfter?.commit)) {
      const recovered = await verifyDurableSquashCommit({
        api,
        policy,
        prNumber: pr.number,
        prId: pr.id,
        baseSha,
        headTree,
        squashSha: prAfter.merge_commit_sha,
        branchTip: branchAfter.commit.sha,
        expectedAtomicReceiptJson: receiptInfo.json,
        expectedAtomicReceiptSha256: receiptInfo.sha256,
        deadline,
      });
      return {
        published: true,
        changed: false,
        recovered: true,
        squashSha: recovered.squashSha,
        branchTip: recovered.branchTip,
        atomicReceiptSha256: recovered.atomicReceiptSha256,
      };
    }
    throw putError;
  }

  requireCondition(isObj(mergeRes) && mergeRes.merged === true, `Pull request #${pr.number} squash merge returned merged=false`);
  const squashSha = oid(mergeRes.sha, "squash merge SHA");
  checkRemainingSeconds(deadline, { nowEpoch: nowFn(), minSeconds: 1, stage: "post-squash durable verification" });
  const branchAfter = await api.get(`branches/${policy.controls.protected_branch}`, { deadline });
  requireCondition(isObj(branchAfter) && isObj(branchAfter.commit), `Missing protected branch '${policy.controls.protected_branch}' after squash`);
  const verified = await verifyDurableSquashCommit({
    api,
    policy,
    prNumber: pr.number,
    prId: pr.id,
    baseSha,
    headTree,
    squashSha,
    branchTip: branchAfter.commit.sha,
    expectedAtomicReceiptJson: receiptInfo.json,
    expectedAtomicReceiptSha256: receiptInfo.sha256,
    deadline,
  });
  return {
    published: true,
    changed: true,
    recovered: false,
    squashSha: verified.squashSha,
    branchTip: verified.branchTip,
    atomicReceiptSha256: verified.atomicReceiptSha256,
  };
}
