import { timingSafeEqual } from "node:crypto";
import { oid, positiveInt, requireCondition } from "./verify-common.mjs";
import { hex64, isObj, sha256Hex } from "./verify-evidence.mjs";

export const RECEIPT_BEGIN_MARKER = "EVOLVE-PRIVATE-RECEIPT-BEGIN";
export const RECEIPT_END_MARKER = "EVOLVE-PRIVATE-RECEIPT-END";

export const REQUIRED_EVIDENCE_KEYS = [
  "base",
  "head",
  "base_tree",
  "head_tree",
  "prior_generation",
  "generation",
  "prior_snapshot",
  "snapshot",
  "member",
  "law",
  "proof",
  "artifact",
  "requires_key",
  "subject_sha256",
  "receipt_sha256",
  "observation_sha256",
  "measurement_sha256",
  "package_sha256",
  "target_sha256",
  "proof_manifest_sha256",
  "policy_sha256",
];

const RAW_MEASUREMENT_KEYS = new Set([
  "trials",
  "baseline_ns",
  "candidate_ns",
  "baseline_exit",
  "candidate_exit",
  "raw_measurements",
  "timings",
  "warmup_pairs",
  "paired_trials",
  "runs",
]);

export function hexEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !/^[0-9a-f]{64}$/.test(a) || !/^[0-9a-f]{64}$/.test(b)) {
    return false;
  }
  return timingSafeEqual(Buffer.from(a, "hex"), Buffer.from(b, "hex"));
}

export function assertNoRawMeasurements(value, label = "payload") {
  const stack = [value];
  while (stack.length > 0) {
    const cur = stack.pop();
    if (Array.isArray(cur)) {
      for (const item of cur) {
        if (item && typeof item === "object") stack.push(item);
      }
    } else if (isObj(cur)) {
      for (const [k, v] of Object.entries(cur)) {
        requireCondition(!RAW_MEASUREMENT_KEYS.has(k), `Raw measurement field '${k}' disallowed in ${label}`);
        if (v && typeof v === "object") stack.push(v);
      }
    }
  }
}

export function assertValidPrincipal(principal, label) {
  requireCondition(isObj(principal), `${label} must be an object`);
  const id = positiveInt(principal.id, `${label}.id`);
  requireCondition(
    typeof principal.login === "string" && principal.login.length > 0 && principal.login.trim() === principal.login,
    `Missing or invalid ${label}.login`,
  );
  requireCondition(
    principal.type === "User" || principal.type === "Bot",
    `Unknown ${label}.type '${principal.type ?? ""}'`,
  );
  return { id, login: principal.login, type: principal.type };
}

export function assertNotControllerPrincipal(principal, controller, label) {
  const resolved = assertValidPrincipal(principal, label);
  requireCondition(
    resolved.id !== controller.id && resolved.login.toLowerCase() !== controller.login.toLowerCase(),
    `Controller-authored work cannot self-publish (${label}: ${resolved.login} / ${resolved.id})`,
  );
  return resolved;
}

export function assertControllerPrincipal(principal, controller, label) {
  const resolved = assertValidPrincipal(principal, label);
  requireCondition(
    resolved.id === controller.id && resolved.login === controller.login && resolved.type === controller.type,
    `Unauthorized controller principal (${label}: ${resolved.login} / ${resolved.id} / ${resolved.type})`,
  );
  return resolved;
}

export function buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 }) {
  return {
    repository_id: policy.repository.id,
    owner_id: policy.repository.owner_id,
    full_name: policy.repository.full_name,
    controller_id: policy.controller.id,
    controller_login: policy.controller.login,
    controller_type: policy.controller.type,
    installation: policy.scope.installation,
    epoch: policy.scope.epoch,
    epoch_started_at: policy.scope.epoch_started_at,
    profile: policy.scope.profile,
    protected_branch: policy.controls.protected_branch,
    ruleset_id: policy.controls.ruleset_id,
    allowed_merge_method: policy.controls.allowed_merge_method,
    trigger_workflow_path: policy.controls.trigger_workflow_path,
    publisher_workflow_path: policy.controls.publisher_workflow_path,
    declared_target: policy.target.declared_target,
    lane: policy.target.allowed_lane,
    private_policy_sha256: hex64(privatePolicySha256, "private_policy_sha256"),
    public_policy_sha256: hex64(publicPolicySha256, "public_policy_sha256"),
  };
}

export function computeOptInDigest({ policy, privatePolicySha256, publicPolicySha256, env = process.env }) {
  const optInVar = policy.publication.opt_in_env_var;
  const noBypassVar = policy.publication.no_bypass_attestation_env_var;
  const body = {
    schema: "evolve.ci.private_opt_in.v1",
    scope: buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 }),
    publication_enabled: policy.publication.enabled === true,
    opt_in_env_var: optInVar,
    opt_in_active: env[optInVar] === "1",
    no_bypass_attestation_env_var: noBypassVar,
    no_bypass_attested: env[noBypassVar] === "1",
  };
  const sha256 = sha256Hex(Buffer.from(JSON.stringify(body), "utf8"));
  return { ...body, sha256 };
}

export function buildContinuityAssumptions() {
  return {
    schema: "evolve.ci.private_assumptions.v1",
    administrative_continuity:
      "Repository visibility, squash-only merge controls, effective main ruleset, checked-out policy digests, and operator opt-in/no-bypass variables are verified at reverify and immediately before publish; continuous absence of out-of-band administrative toggles across [issuance.issued, decision.at] is an explicit assumption.",
    trusted_clock: "Workflow timestamps and decision.at rely on runner and GitHub API clocks.",
    atomic_squash_and_receipt:
      "GitHub squash merge commits the candidate tree and atomic receipt in one synchronous operation.",
  };
}

export function buildPublisherIdentity({ policy, runId, runAttempt, headSha }) {
  const body = {
    schema: "evolve.ci.private_publisher.v1",
    installation: policy.scope.installation,
    repository_id: policy.repository.id,
    owner_id: policy.repository.owner_id,
    full_name: policy.repository.full_name,
    controller_id: policy.controller.id,
    workflow_path: policy.controls.publisher_workflow_path,
    head_branch: policy.controls.protected_branch,
    head_sha: oid(headSha, "publisher head_sha"),
    run_id: positiveInt(runId, "publisher run_id"),
    run_attempt: positiveInt(runAttempt, "publisher run_attempt"),
  };
  const sha256 = sha256Hex(Buffer.from(JSON.stringify(body), "utf8"));
  return { ...body, sha256 };
}

function resolveAuthorForReceipt(pr, policy, authorLogin) {
  const author = assertNotControllerPrincipal(pr?.user, policy.controller, "pr.user");
  if (authorLogin === null || authorLogin === undefined) {
    return author;
  }
  requireCondition(typeof authorLogin === "string" && authorLogin.length > 0, "Missing pull request author");
  requireCondition(
    authorLogin.toLowerCase() !== policy.controller.login.toLowerCase(),
    `Controller-authored work cannot self-publish (stored author: ${authorLogin})`,
  );
  return { ...author, login: authorLogin };
}

export function buildPreVerificationTicket({
  policy,
  privatePolicySha256,
  publicPolicySha256,
  pr,
  authorLogin = null,
  baseSha,
  headSha,
  headTree,
  triggerRunId,
  triggerRunAttempt,
  origin,
  issued,
  expiry,
}) {
  const validOrigin = positiveInt(origin, "origin");
  const validIssued = positiveInt(issued, "issued");
  const validExpiry = positiveInt(expiry, "expiry");
  const maxBudget = positiveInt(policy.budget_seconds, "budget_seconds");
  requireCondition(validExpiry <= validOrigin + maxBudget, "Ticket expiry exceeds trusted budget");
  requireCondition(validIssued >= validOrigin && validIssued < validExpiry, "Ticket issuance outside budget window");
  const author = resolveAuthorForReceipt(pr, policy, authorLogin);

  const subject = {
    scope: buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 }),
    pr_number: positiveInt(pr.number, "pr.number"),
    pr_id: positiveInt(pr.id, "pr.id"),
    author_id: author.id,
    author: author.login,
    author_type: author.type,
    base: oid(baseSha, "baseSha"),
    head: oid(headSha, "headSha"),
    head_tree: oid(headTree, "headTree"),
    trigger_run_id: positiveInt(triggerRunId, "triggerRunId"),
    trigger_run_attempt: positiveInt(triggerRunAttempt, "triggerRunAttempt"),
    origin: validOrigin,
    deadline: validExpiry,
  };
  const subjectSha256 = sha256Hex(Buffer.from(JSON.stringify(subject), "utf8"));
  const ticketBody = {
    schema: "evolve.ci.private_ticket.v1",
    subject_sha256: subjectSha256,
    origin: validOrigin,
    issued: validIssued,
    expiry: validExpiry,
  };
  const nonce = sha256Hex(Buffer.from(`evolve.private.ticket.v1\n${JSON.stringify(ticketBody)}\n`, "utf8"));
  return {
    schema: "evolve.ci.private_ticket.v1",
    nonce,
    subjectSha256,
    origin: validOrigin,
    issued: validIssued,
    expiry: validExpiry,
    subject,
  };
}

export function computeProtectedGoal({
  policy,
  privatePolicySha256,
  publicPolicy,
  publicPolicySha256,
  evidence,
}) {
  assertNoRawMeasurements(evidence, "goal evidence");
  requireCondition(
    isObj(publicPolicy) &&
      typeof publicPolicy.objective_caller === "string" &&
      publicPolicy.objective_caller.length > 0,
    "Missing publicPolicy.objective_caller for protected goal",
  );
  const body = {
    schema: "evolve.private.goal.v1",
    scope: buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 }),
    objective: {
      caller: publicPolicy.objective_caller,
    },
    workload: {
      target_sha256: hex64(evidence.target_sha256, "target_sha256"),
      law: hex64(evidence.law, "law"),
      requires_key: hex64(evidence.requires_key, "requires_key"),
      subject_sha256: hex64(evidence.subject_sha256, "subject_sha256"),
    },
    baseline: {
      base: oid(evidence.base, "base"),
      base_tree: oid(evidence.base_tree, "base_tree"),
      prior_generation: String(evidence.prior_generation),
      prior_snapshot: hex64(evidence.prior_snapshot, "prior_snapshot"),
    },
    comparison: {
      measurement_sha256: hex64(evidence.measurement_sha256, "measurement_sha256"),
      observation_sha256: hex64(evidence.observation_sha256, "observation_sha256"),
      receipt_sha256: hex64(evidence.receipt_sha256, "receipt_sha256"),
    },
  };
  const sha256 = sha256Hex(Buffer.from(JSON.stringify(body), "utf8"));
  return { sha256, ...body };
}

export function parseEvidenceObject(ev, { headSha, publicPolicySha256, baseSha = null, headTree = null }) {
  requireCondition(isObj(ev), "Invalid read-only re-verification evidence");
  assertNoRawMeasurements(ev, "re-verification evidence");
  for (const key of REQUIRED_EVIDENCE_KEYS) {
    requireCondition(
      typeof ev[key] === "string" && ev[key].length > 0,
      `Incomplete read-only re-verification evidence: missing ${key}`,
    );
  }
  const base = oid(ev.base, "evidence.base");
  const head = oid(ev.head, "evidence.head");
  requireCondition(head === headSha, "Re-verification head commit mismatch");
  if (baseSha !== null && baseSha !== undefined) {
    requireCondition(base === oid(baseSha, "baseSha"), "Re-verification base commit mismatch");
  }
  requireCondition(base !== head, "Re-verification base and head commits must differ");
  const baseTree = oid(ev.base_tree, "evidence.base_tree");
  const resolvedHeadTree = oid(ev.head_tree, "evidence.head_tree");
  if (headTree !== null && headTree !== undefined) {
    requireCondition(resolvedHeadTree === oid(headTree, "headTree"), "Re-verification head tree mismatch");
  }
  requireCondition(baseTree !== resolvedHeadTree, "Re-verification base and head trees must differ");
  const priorGen = Number(ev.prior_generation);
  const gen = Number(ev.generation);
  requireCondition(
    Number.isSafeInteger(priorGen) &&
      priorGen >= 0 &&
      String(priorGen) === ev.prior_generation &&
      Number.isSafeInteger(gen) &&
      gen === priorGen + 1 &&
      String(gen) === ev.generation,
    "Re-verification generation transition invalid",
  );
  requireCondition(
    hex64(ev.policy_sha256, "evidence.policy_sha256") === publicPolicySha256,
    "Re-verification public policy digest mismatch",
  );
  for (const key of [
    "prior_snapshot",
    "snapshot",
    "member",
    "law",
    "proof",
    "artifact",
    "requires_key",
    "subject_sha256",
    "receipt_sha256",
    "observation_sha256",
    "measurement_sha256",
    "package_sha256",
    "target_sha256",
    "proof_manifest_sha256",
  ]) {
    hex64(ev[key], `evidence.${key}`);
  }
  requireCondition(ev.prior_snapshot !== ev.snapshot, "Re-verification snapshot did not advance");
  return ev;
}

export function buildEvidenceArtifactName({ runId, runAttempt, ticketNonce }) {
  const validRunId = positiveInt(runId, "artifact runId");
  const validAttempt = positiveInt(runAttempt, "artifact runAttempt");
  const validNonce = hex64(ticketNonce, "artifact ticketNonce");
  return `evolve-private-evidence-${validRunId}-${validAttempt}-${validNonce.slice(0, 16)}`;
}

export function normalizeArtifactDigest(value, label = "artifact digest") {
  requireCondition(typeof value === "string" && value.length > 0, `Missing ${label}`);
  const trimmed = value.trim();
  const rawHex = trimmed.startsWith("sha256:") ? trimmed.slice(7) : trimmed;
  return hex64(rawHex, label);
}

export function validateEvidenceArtifactRecord(
  artifact,
  { runId = null, runAttempt = null, ticketNonce = null, label = "evidence artifact" } = {},
) {
  requireCondition(isObj(artifact), `Missing ${label}`);
  const id = positiveInt(artifact.id, `${label}.id`);
  requireCondition(typeof artifact.name === "string" && artifact.name.length > 0, `Missing ${label}.name`);
  if (runId !== null && runAttempt !== null && ticketNonce !== null) {
    const expectedName = buildEvidenceArtifactName({ runId, runAttempt, ticketNonce });
    requireCondition(artifact.name === expectedName, `${label}.name mismatch`);
  } else {
    requireCondition(
      /^evolve-private-evidence-[1-9][0-9]*-[1-9][0-9]*-[0-9a-f]{16}$/.test(artifact.name),
      `Invalid ${label}.name`,
    );
  }
  const digestSha256 = normalizeArtifactDigest(artifact.digest_sha256, `${label}.digest_sha256`);
  const manifestSha256 = hex64(artifact.manifest_sha256, `${label}.manifest_sha256`);
  return {
    id,
    name: artifact.name,
    digest_sha256: digestSha256,
    manifest_sha256: manifestSha256,
  };
}

export function buildAtomicReceipt({
  policy,
  privatePolicySha256,
  publicPolicy,
  publicPolicySha256,
  pr,
  authorLogin = null,
  baseSha,
  headSha,
  baseTree,
  headTree,
  triggerRunId,
  triggerRunAttempt,
  origin,
  deadline,
  began,
  ended,
  decisionAt,
  publisher,
  reverifyRunId,
  reverifyRunAttempt,
  ticket,
  goal,
  evidence,
  evidenceArtifact,
}) {
  assertNoRawMeasurements(evidence, "atomic receipt evidence");
  const expectedPublisher = buildPublisherIdentity({
    policy,
    runId: publisher.run_id,
    runAttempt: publisher.run_attempt,
    headSha: publisher.head_sha,
  });
  requireCondition(hexEqual(publisher.sha256, expectedPublisher.sha256), "Publisher identity digest mismatch");

  const validOrigin = positiveInt(origin, "origin");
  const validDeadline = positiveInt(deadline, "deadline");
  const validBegan = positiveInt(began, "began");
  const validEnded = positiveInt(ended, "ended");
  const validDecisionAt = positiveInt(decisionAt, "decisionAt");
  requireCondition(
    validDeadline <= validOrigin + positiveInt(policy.budget_seconds, "budget_seconds"),
    "Atomic receipt deadline exceeds budget",
  );
  requireCondition(
    validOrigin <= validBegan &&
      validBegan <= validEnded &&
      validEnded <= validDecisionAt &&
      validDecisionAt < validDeadline,
    "Atomic receipt timestamps outside budget window",
  );

  const resolvedTicket =
    ticket ??
    buildPreVerificationTicket({
      policy,
      privatePolicySha256,
      publicPolicySha256,
      pr,
      authorLogin,
      baseSha,
      headSha,
      headTree,
      triggerRunId,
      triggerRunAttempt,
      origin: validOrigin,
      issued: validBegan,
      expiry: validDeadline,
    });
  requireCondition(
    resolvedTicket.origin === validOrigin &&
      resolvedTicket.issued === validBegan &&
      resolvedTicket.expiry === validDeadline,
    "Atomic receipt ticket/budget/issuance mismatch",
  );
  const resolvedArtifact = validateEvidenceArtifactRecord(evidenceArtifact, {
    runId: reverifyRunId,
    runAttempt: reverifyRunAttempt,
    ticketNonce: resolvedTicket.nonce,
    label: "decision.evidence_artifact",
  });
  const resolvedGoal =
    goal ??
    computeProtectedGoal({
      policy,
      privatePolicySha256,
      publicPolicy,
      publicPolicySha256,
      evidence,
    });
  const author = resolveAuthorForReceipt(pr, policy, authorLogin);

  const body = {
    schema: "evolve.ci.private_receipt.v1",
    scope: buildProtectedScope(policy, { privatePolicySha256, publicPolicySha256 }),
    budget: {
      origin: validOrigin,
      deadline: validDeadline,
      budget_seconds: policy.budget_seconds,
    },
    issuance: {
      schema: resolvedTicket.schema,
      nonce: hex64(resolvedTicket.nonce, "ticket.nonce"),
      subject_sha256: hex64(resolvedTicket.subjectSha256, "ticket.subjectSha256"),
      issued: positiveInt(resolvedTicket.issued, "ticket.issued"),
      expiry: positiveInt(resolvedTicket.expiry, "ticket.expiry"),
    },
    verification: {
      began: validBegan,
      ended: validEnded,
    },
    decision: {
      kind: "write",
      at: validDecisionAt,
      changed: true,
      eligible: true,
      human_required: false,
      lane: policy.target.allowed_lane,
      evidence_artifact: resolvedArtifact,
    },
    assumptions: buildContinuityAssumptions(),
    publisher: expectedPublisher,
    reverify: {
      run_id: positiveInt(reverifyRunId, "reverifyRunId"),
      run_attempt: positiveInt(reverifyRunAttempt, "reverifyRunAttempt"),
    },
    goal: {
      sha256: hex64(resolvedGoal.sha256, "goal.sha256"),
      objective: resolvedGoal.objective,
      workload: resolvedGoal.workload,
      baseline: resolvedGoal.baseline,
      comparison: resolvedGoal.comparison,
    },
    subject: {
      pr_number: positiveInt(pr.number, "pr.number"),
      pr_id: positiveInt(pr.id, "pr.id"),
      author_id: author.id,
      author: author.login,
      author_type: author.type,
      base: oid(baseSha, "baseSha"),
      head: oid(headSha, "headSha"),
      base_tree: oid(baseTree, "baseTree"),
      head_tree: oid(headTree, "headTree"),
      trigger_run_id: positiveInt(triggerRunId, "triggerRunId"),
      trigger_run_attempt: positiveInt(triggerRunAttempt, "triggerRunAttempt"),
    },
    evidence: {
      prior_generation: String(evidence.prior_generation),
      generation: String(evidence.generation),
      prior_snapshot: hex64(evidence.prior_snapshot, "prior_snapshot"),
      snapshot: hex64(evidence.snapshot, "snapshot"),
      member: hex64(evidence.member, "member"),
      law: hex64(evidence.law, "law"),
      proof: hex64(evidence.proof, "proof"),
      artifact: hex64(evidence.artifact, "artifact"),
      requires_key: hex64(evidence.requires_key, "requires_key"),
      subject_sha256: hex64(evidence.subject_sha256, "subject_sha256"),
      receipt_sha256: hex64(evidence.receipt_sha256, "receipt_sha256"),
      observation_sha256: hex64(evidence.observation_sha256, "observation_sha256"),
      measurement_sha256: hex64(evidence.measurement_sha256, "measurement_sha256"),
      package_sha256: hex64(evidence.package_sha256, "package_sha256"),
      proof_manifest_sha256: hex64(evidence.proof_manifest_sha256, "proof_manifest_sha256"),
    },
  };
  assertNoRawMeasurements(body, "atomic receipt");
  const json = JSON.stringify(body);
  const sha256 = sha256Hex(Buffer.from(json, "utf8"));
  const ticketNonce = resolvedTicket.nonce;
  const commitTitle = `evolve(private): admit ${body.evidence.member.slice(0, 12)} (#${body.subject.pr_number})`;
  const commitMessage = [
    `Atomic-Receipt-SHA256: ${sha256}`,
    `Ticket-Nonce: ${ticketNonce}`,
    `Protected-Goal-SHA256: ${resolvedGoal.sha256}`,
    `Decision-At: ${validDecisionAt}`,
    `Evidence-Artifact-ID: ${resolvedArtifact.id}`,
    `Evidence-Artifact-Name: ${resolvedArtifact.name}`,
    `Evidence-Artifact-Digest: sha256:${resolvedArtifact.digest_sha256}`,
    `Evidence-Manifest-SHA256: ${resolvedArtifact.manifest_sha256}`,
    `Reverify-Run: ${body.reverify.run_id} (${body.reverify.run_attempt})`,
    `Publisher-SHA256: ${expectedPublisher.sha256}`,
    `PR: #${body.subject.pr_number} (${body.subject.pr_id})`,
    `Base: ${body.subject.base}`,
    `Head: ${body.subject.head}`,
    `Tree: ${body.subject.head_tree}`,
    "",
    RECEIPT_BEGIN_MARKER,
    json,
    RECEIPT_END_MARKER,
  ].join("\n");
  return {
    body,
    json,
    sha256,
    ticketNonce,
    goalSha256: resolvedGoal.sha256,
    evidenceArtifact: resolvedArtifact,
    commitTitle,
    commitMessage,
  };
}

export function parseAtomicReceiptFromCommitMessage(message) {
  requireCondition(typeof message === "string" && message.length > 0, "Missing squash commit message");
  const lines = message.split(/\r?\n/);
  const beginIdxs = [];
  const endIdxs = [];
  for (let i = 0; i < lines.length; i += 1) {
    if (lines[i] === RECEIPT_BEGIN_MARKER) beginIdxs.push(i);
    if (lines[i] === RECEIPT_END_MARKER) endIdxs.push(i);
  }
  requireCondition(
    beginIdxs.length === 1 && endIdxs.length === 1 && endIdxs[0] === beginIdxs[0] + 2,
    "Squash commit message must contain exactly one atomic receipt block",
  );
  const rawJson = lines[beginIdxs[0] + 1];
  requireCondition(typeof rawJson === "string" && rawJson.length > 0, "Empty atomic receipt block");
  const parsed = JSON.parse(rawJson);
  requireCondition(isObj(parsed) && parsed.schema === "evolve.ci.private_receipt.v1", "Invalid atomic receipt schema");
  assertNoRawMeasurements(parsed, "stored atomic receipt");
  const sha256 = sha256Hex(Buffer.from(rawJson, "utf8"));
  const headerLines = new Map();
  for (const line of lines.slice(0, beginIdxs[0])) {
    const colon = line.indexOf(": ");
    if (colon > 0) {
      const key = line.slice(0, colon);
      requireCondition(!headerLines.has(key), `Duplicate atomic receipt header: ${key}`);
      headerLines.set(key, line.slice(colon + 2));
    }
  }
  requireCondition(
    hexEqual(headerLines.get("Atomic-Receipt-SHA256"), sha256),
    "Atomic-Receipt-SHA256 header mismatch",
  );
  requireCondition(
    headerLines.get("Ticket-Nonce") === parsed.issuance?.nonce,
    "Ticket-Nonce header mismatch",
  );
  requireCondition(
    headerLines.get("Protected-Goal-SHA256") === parsed.goal?.sha256,
    "Protected-Goal-SHA256 header mismatch",
  );
  requireCondition(
    headerLines.get("Decision-At") === String(parsed.decision?.at),
    "Decision-At header mismatch",
  );
  requireCondition(
    headerLines.get("Evidence-Artifact-ID") === String(parsed.decision?.evidence_artifact?.id),
    "Evidence-Artifact-ID header mismatch",
  );
  requireCondition(
    headerLines.get("Evidence-Artifact-Name") === parsed.decision?.evidence_artifact?.name,
    "Evidence-Artifact-Name header mismatch",
  );
  requireCondition(
    headerLines.get("Evidence-Artifact-Digest") === `sha256:${parsed.decision?.evidence_artifact?.digest_sha256}`,
    "Evidence-Artifact-Digest header mismatch",
  );
  requireCondition(
    headerLines.get("Evidence-Manifest-SHA256") === parsed.decision?.evidence_artifact?.manifest_sha256,
    "Evidence-Manifest-SHA256 header mismatch",
  );
  return { rawJson, parsed, sha256 };
}
