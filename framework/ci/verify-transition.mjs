import { oid, positiveInt, requireCondition } from "./verify-common.mjs";
import { hex64, isObj } from "./verify-evidence.mjs";

const ZERO_LAW = "0".repeat(64);

export function validatePreAdmitQuery(queryStdout) {
  requireCondition(typeof queryStdout === "string" && queryStdout.length > 0, "Missing pre-admit evolve query output");
  const preQuery = JSON.parse(queryStdout);
  requireCondition(isObj(preQuery), "Invalid pre-admit evolve query output");
  requireCondition(hex64(preQuery.law, "pre-admit query law") === ZERO_LAW, "Pre-admit query law mismatch");
  requireCondition(
    Number.isSafeInteger(preQuery.generation) && preQuery.generation >= 0,
    "Invalid pre-admit query generation",
  );
  const snapshot = hex64(preQuery.snapshot, "pre-admit query snapshot");
  requireCondition(Array.isArray(preQuery.items), "Invalid pre-admit query items");
  requireCondition(preQuery.generation > 0 || preQuery.items.length === 0, "Unexpected pre-admit query items at generation 0");
  return { generation: preQuery.generation, snapshot, items: preQuery.items };
}

export function validateAdmitTransition(
  admitStdout,
  { base, head, receipt, receiptSha, prevGeneration, prevSnapshot, queryStdout },
) {
  requireCondition(typeof admitStdout === "string" && admitStdout.length > 0, "Missing evolve admit output");
  const admitOut = JSON.parse(admitStdout);
  requireCondition(isObj(admitOut), "Invalid evolve admit output");
  const reg = isObj(receipt) ? receipt.registry : null;
  requireCondition(isObj(reg), "Missing receipt registry entry");
  const expectedReceiptSha = hex64(receiptSha, "receipt_sha256");
  requireCondition(Number.isSafeInteger(prevGeneration) && prevGeneration >= 0, "Invalid previous generation");
  const cleanPrevSnapshot = hex64(prevSnapshot, "previous snapshot");
  positiveInt(admitOut.generation, "admit generation");
  requireCondition(
    admitOut.accepted === true &&
      oid(admitOut.base, "admit base") === base &&
      oid(admitOut.head, "admit head") === head &&
      hex64(admitOut.member, "admit member") === hex64(reg.member, "registry.member") &&
      hex64(admitOut.law, "admit law") === hex64(reg.law, "registry.law") &&
      hex64(admitOut.proof, "admit proof") === hex64(reg.proof, "registry.proof") &&
      hex64(admitOut.artifact, "admit artifact") === hex64(reg.artifact, "registry.artifact") &&
      hex64(admitOut.requires_key, "admit requires_key") === hex64(reg.requires_key, "registry.requires_key") &&
      hex64(admitOut.snapshot, "admit snapshot") &&
      hex64(admitOut.receipt_sha256, "admit receipt_sha256") === expectedReceiptSha,
    "Admission output mismatch",
  );
  requireCondition(
    Number.isSafeInteger(admitOut.prior_generation) && admitOut.prior_generation === prevGeneration,
    "Admission prior_generation does not match host state",
  );
  requireCondition(admitOut.generation === prevGeneration + 1, "Admission generation did not advance by 1");
  requireCondition(
    hex64(admitOut.prior_snapshot, "admit prior_snapshot") === cleanPrevSnapshot,
    "Admission prior_snapshot does not match host state",
  );
  requireCondition(admitOut.snapshot !== cleanPrevSnapshot, "Admission snapshot did not advance");

  requireCondition(typeof queryStdout === "string" && queryStdout.length > 0, "Missing persisted query output");
  const queryOut = JSON.parse(queryStdout);
  requireCondition(isObj(queryOut), "Invalid evolve query output");
  requireCondition(hex64(queryOut.law, "query law") === admitOut.law, "Persisted query law mismatch");
  requireCondition(positiveInt(queryOut.generation, "query generation") === admitOut.generation, "Persisted query generation mismatch");
  requireCondition(hex64(queryOut.snapshot, "query snapshot") === admitOut.snapshot, "Persisted query snapshot mismatch");
  requireCondition(Array.isArray(queryOut.items) && queryOut.items.length >= 1, "Persisted query returned no entries");
  for (const item of queryOut.items) {
    requireCondition(
      isObj(item) &&
        hex64(item.member, "query item.member") &&
        hex64(item.law, "query item.law") === admitOut.law &&
        hex64(item.proof, "query item.proof") &&
        hex64(item.artifact, "query item.artifact") &&
        hex64(item.requires_key, "query item.requires_key") &&
        item.available === false,
      "Persisted ungranted query item invalid or unexpectedly available",
    );
  }
  const matches = queryOut.items.filter((item) => item.member === admitOut.member);
  requireCondition(
    matches.length === 1 && queryOut.items[0].member === admitOut.member,
    "Persisted query did not return offered member once as latest entry",
  );
  const hit = matches[0];
  requireCondition(
    hit.law === admitOut.law &&
      hit.proof === admitOut.proof &&
      hit.artifact === admitOut.artifact &&
      hit.requires_key === admitOut.requires_key &&
      hit.available === false,
    "Persisted query offered member identity mismatch",
  );
  return { admitOut, queryOut };
}

export function deriveReportEvidence({ base, head, baseTree, headTree, preState, queryOut, evidence, policySha256 }) {
  const latest = queryOut.items[0];
  return {
    base: oid(base, "base"),
    head: oid(head, "head"),
    base_tree: oid(baseTree, "base_tree"),
    head_tree: oid(headTree, "head_tree"),
    prior_generation: String(preState.generation),
    generation: String(queryOut.generation),
    prior_snapshot: hex64(preState.snapshot, "prior_snapshot"),
    snapshot: hex64(queryOut.snapshot, "snapshot"),
    member: hex64(latest.member, "member"),
    law: hex64(queryOut.law, "law"),
    proof: hex64(latest.proof, "proof"),
    artifact: hex64(latest.artifact, "artifact"),
    requires_key: hex64(latest.requires_key, "requires_key"),
    subject_sha256: hex64(evidence.subjectSha, "subject_sha256"),
    receipt_sha256: hex64(evidence.receiptSha, "receipt_sha256"),
    observation_sha256: hex64(evidence.observationSha, "observation_sha256"),
    measurement_sha256: hex64(evidence.measurementSha, "measurement_sha256"),
    package_sha256: hex64(evidence.packageSha256, "package_sha256"),
    target_sha256: hex64(evidence.targetSha256, "target_sha256"),
    proof_manifest_sha256: hex64(evidence.afterProofManifestSha, "proof_manifest_sha256"),
    policy_sha256: hex64(policySha256, "policy_sha256"),
  };
}
