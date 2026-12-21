import { createHash } from "node:crypto";
import fs from "node:fs";
import { ensureRegularFileNoSymlinks, oid, positiveInt, requireCondition } from "./verify-common.mjs";

export const sha256Hex = (buf) => createHash("sha256").update(buf).digest("hex");
export const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
export const nonEmpty = (v) => typeof v === "string" && v.length > 0;

export function hex64(v, label) {
  requireCondition(typeof v === "string" && /^[0-9a-f]{64}$/.test(v), `Invalid ${label} SHA256`);
  return v;
}

export function readVerifiedSide(outDir, side) {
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
    const parts = rel.split("/");
    requireCondition(
      rel && !rel.startsWith("/") && !parts.some((p) => p === "" || p === "." || p === "..") && !byNorm.has(rel),
      `Invalid entry in ${side}/proof-hashes.txt`,
    );
    byNorm.set(rel, m[1]);
  }
  requireCondition(byNorm.get("entry/entry.verdict") === imageSha, `Verdict mismatch in ${side}/proof-hashes.txt`);
  const canonical = [...byNorm.entries()]
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .map(([k, v]) => `${v}  ${k}\n`)
    .join("");
  return {
    imageSha,
    proofSha: sha256Hex(Buffer.from(canonical, "utf8")),
    proofManifestSha: sha256Hex(Buffer.from(raw, "utf8")),
  };
}

function readRegularJsonWithDigest(outDir, relPath, label) {
  const filePath = ensureRegularFileNoSymlinks(outDir, relPath);
  const rawBuf = fs.readFileSync(filePath);
  requireCondition(rawBuf.length > 0, `Empty gate ${relPath}`);
  const sha256 = sha256Hex(rawBuf);
  const data = JSON.parse(rawBuf.toString("utf8"));
  requireCondition(isObj(data), `Invalid gate ${label} object`);
  return { data, sha256 };
}

export function validateTransportReceipt(outDir, { base, head, tree, baseTree, preflight, policySha256, deadline }) {
  requireCondition(
    isObj(preflight) &&
      nonEmpty(preflight.key) &&
      nonEmpty(preflight.workload) &&
      nonEmpty(preflight.base_crate) &&
      nonEmpty(preflight.generator) &&
      (preflight.mode === "delta" || preflight.mode === "crate") &&
      (preflight.caller === null || nonEmpty(preflight.caller)),
    "Invalid gate preflight output",
  );
  const expectedDeadline = positiveInt(deadline, "deadline");
  const { data: receipt, sha256: receiptSha } = readRegularJsonWithDigest(outDir, "receipt.json", "receipt.json");
  const { qualification: q, target, law, provider, proof, build, predecessor: pred, registry: reg, benchmark: bench } = receipt;
  requireCondition(receipt.schema === "evolve.ci.receipt.v1", "Unexpected receipt schema");
  requireCondition(
    isObj(q) && q.level === "local_qualification" && q.authenticated_publication === false && q.challenge_verified === false,
    "Receipt missing explicit local-only qualification",
  );
  requireCondition(
    oid(receipt.base, "receipt base") === base && oid(receipt.head, "receipt head") === head && receipt.base !== receipt.head,
    "Receipt commit mismatch",
  );
  requireCondition(oid(receipt.tree, "receipt tree") === tree && oid(receipt.base_tree, "receipt base_tree") === baseTree, "Receipt tree mismatch");
  requireCondition(
    receipt.key === preflight.key &&
      isObj(provider) &&
      provider.key === preflight.key &&
      provider.mode === preflight.mode &&
      hex64(provider.package_sha256, "provider.package_sha256") &&
      isObj(provider.files) &&
      Object.keys(provider.files).length > 0 &&
      !Object.hasOwn(provider.files, "manifest.json") &&
      isObj(target) &&
      target.workload === preflight.workload &&
      target.mode === preflight.mode &&
      target.caller === preflight.caller &&
      target.base_crate === preflight.base_crate &&
      hex64(target.policy_sha256, "target.policy_sha256") === hex64(policySha256, "policy_sha256") &&
      hex64(target.sha256, "target.sha256"),
    "Receipt target or policy mismatch",
  );
  const before = readVerifiedSide(outDir, "before");
  const after = readVerifiedSide(outDir, "after");
  requireCondition(before.imageSha !== after.imageSha, "Verified images must be distinct");
  requireCondition(
    isObj(law) &&
      isObj(proof) &&
      isObj(build) &&
      isObj(pred) &&
      isObj(reg) &&
      hex64(reg.member, "registry.member") &&
      hex64(reg.requires_key, "registry.requires_key") &&
      hex64(law.sha256, "law.sha256") === hex64(reg.law, "registry.law") &&
      hex64(proof.before_sha256, "proof.before_sha256") === before.proofSha &&
      hex64(proof.after_sha256, "proof.after_sha256") === after.proofSha &&
      hex64(proof.before_verdict_sha256, "proof.before_verdict_sha256") === before.imageSha &&
      hex64(proof.after_verdict_sha256, "proof.after_verdict_sha256") === after.imageSha &&
      hex64(build.before_artifact_sha256, "build.before_artifact_sha256") === before.imageSha &&
      hex64(build.after_artifact_sha256, "build.after_artifact_sha256") === after.imageSha &&
      hex64(pred.proof_sha256, "predecessor.proof_sha256") === before.proofSha &&
      hex64(pred.verdict_sha256, "predecessor.verdict_sha256") === before.imageSha &&
      hex64(pred.artifact_sha256, "predecessor.artifact_sha256") === before.imageSha &&
      hex64(reg.proof, "registry.proof") === after.proofSha &&
      hex64(reg.artifact, "registry.artifact") === after.imageSha,
    "Receipt image or proof hash mismatch",
  );
  const obj = isObj(bench) ? bench.objective : null;
  requireCondition(
    isObj(bench) &&
      bench.workload_id === preflight.workload &&
      bench.generator === preflight.generator &&
      hex64(bench.measurement_sha256, "benchmark.measurement_sha256") &&
      isObj(obj) &&
      nonEmpty(obj.caller) &&
      obj.verdict_byte === "01" &&
      hex64(obj.artifact_sha256, "objective.artifact_sha256") === hex64(build.objective_artifact_sha256, "build.objective_artifact_sha256") &&
      obj.artifact_sha256 === hex64(proof.objective_verdict_sha256, "proof.objective_verdict_sha256") &&
      hex64(obj.proof_sha256, "objective.proof_sha256") === hex64(proof.objective_sha256, "proof.objective_sha256"),
    "Receipt objective verdict mismatch",
  );
  const buildDeadline = positiveInt(build.deadline_epoch, "build.deadline_epoch");
  const benchDeadline = positiveInt(bench.deadline_epoch, "benchmark.deadline_epoch");
  requireCondition(buildDeadline === benchDeadline, "Receipt build and benchmark deadlines mismatch");
  requireCondition(
    buildDeadline === expectedDeadline && benchDeadline === expectedDeadline,
    "Receipt deadlines do not match original deadline",
  );
  return { receipt, receiptSha, afterProofManifestSha: after.proofManifestSha };
}

export function validateSubject(outDir, { base, head, tree, baseTree, preflight, policySha256, deadline, receipt }) {
  requireCondition(isObj(receipt), "Missing validated receipt for subject linkage");
  const expectedDeadline = positiveInt(deadline, "deadline");
  const { data: subject, sha256: subjectSha } = readRegularJsonWithDigest(outDir, "subject.json", "subject.json");
  requireCondition(subject.schema === "evolve.ci.subject.v1", "Unexpected subject schema");
  requireCondition(
    oid(subject.base, "subject base") === base &&
      oid(subject.head, "subject head") === head &&
      subject.base !== subject.head &&
      oid(subject.base_tree, "subject base_tree") === baseTree &&
      oid(subject.head_tree, "subject head_tree") === tree,
    "Subject git identity mismatch",
  );
  requireCondition(subject.key === preflight.key && subject.mode === preflight.mode, "Subject key or mode mismatch");
  const subjectDeadline = positiveInt(subject.deadline_epoch, "subject.deadline_epoch");
  requireCondition(subjectDeadline === expectedDeadline, "Subject deadline does not match original deadline");
  const { workload: wl, policy: pol, sdk, submitted: sub, protected_closure: prot } = subject;
  const expectedPolicySha = hex64(policySha256, "policy_sha256");
  requireCondition(
    isObj(wl) &&
      wl.workload === preflight.workload &&
      wl.caller === preflight.caller &&
      wl.base_crate === preflight.base_crate &&
      wl.generator === preflight.generator &&
      nonEmpty(wl.law_module) &&
      nonEmpty(wl.law_symbol) &&
      nonEmpty(wl.entry_signature) &&
      hex64(wl.policy_sha256, "subject.workload.policy_sha256") === expectedPolicySha &&
      isObj(pol) &&
      hex64(pol.sha256, "subject.policy.sha256") === expectedPolicySha,
    "Subject workload or policy mismatch",
  );
  requireCondition(
    isObj(sdk) &&
      hex64(sdk.release_sha256, "subject.sdk.release_sha256") &&
      hex64(sdk.rattle_compiler_sha256, "subject.sdk.rattle_compiler_sha256") &&
      hex64(sdk.rattle_source_sha256, "subject.sdk.rattle_source_sha256") &&
      isObj(sub) &&
      hex64(sub.sha256, "subject.submitted.sha256") &&
      isObj(sub.files) &&
      isObj(prot) &&
      hex64(prot.sha256, "subject.protected_closure.sha256"),
    "Subject digest fields invalid",
  );
  const tc = receipt.toolchain;
  const tgt = receipt.target;
  const prv = receipt.provider;
  requireCondition(
    isObj(tc) &&
      sdk.release_sha256 === hex64(tc.sdk_release_sha256, "toolchain.sdk_release_sha256") &&
      sdk.rattle_compiler_sha256 === hex64(tc.rattle_compiler_sha256, "toolchain.rattle_compiler_sha256") &&
      sdk.rattle_source_sha256 === hex64(tc.rattle_source_sha256, "toolchain.rattle_source_sha256"),
    "Subject SDK mismatch against receipt",
  );
  const expectedManifestSha = tgt?.manifest_sha256 ?? null;
  if (expectedManifestSha !== null) {
    hex64(expectedManifestSha, "target.manifest_sha256");
  }
  requireCondition(
    isObj(tgt) &&
      wl.law_module === receipt.law?.module &&
      wl.law_symbol === receipt.law?.symbol &&
      wl.entry_signature === tgt.entry_signature &&
      (wl.manifest_sha256 ?? null) === expectedManifestSha &&
      (sub.manifest_sha256 ?? null) === expectedManifestSha,
    "Subject target mismatch against receipt",
  );
  requireCondition(isObj(prv) && isObj(prv.files), "Receipt missing provider.files");
  const prefix = `library/implementations/${preflight.key}/`;
  const expectedSubCount = Object.keys(prv.files).length + (expectedManifestSha !== null ? 1 : 0);
  requireCondition(Object.keys(sub.files).length === expectedSubCount, "Subject submitted file count mismatch");
  for (const [rel, sha] of Object.entries(prv.files)) {
    requireCondition(
      Object.hasOwn(sub.files, `${prefix}${rel}`) && sub.files[`${prefix}${rel}`] === hex64(sha, `provider.files.${rel}`),
      `Subject submitted file mismatch at ${rel}`,
    );
  }
  if (expectedManifestSha !== null) {
    requireCondition(
      Object.hasOwn(sub.files, `${prefix}manifest.json`) && sub.files[`${prefix}manifest.json`] === expectedManifestSha,
      "Subject manifest.json digest mismatch",
    );
  }
  return { subject, subjectSha };
}

export function validateObservation(outDir, { base, head, tree, baseTree, preflight, receipt, receiptSha, subjectSha }) {
  const measPath = ensureRegularFileNoSymlinks(outDir, "measurement.json");
  const rawMeasBuf = fs.readFileSync(measPath);
  requireCondition(rawMeasBuf.length > 0, "Empty gate measurement.json");
  const measurementSha = sha256Hex(rawMeasBuf);
  requireCondition(
    hex64(receipt?.benchmark?.measurement_sha256, "receipt.benchmark.measurement_sha256") === measurementSha,
    "Receipt measurement digest mismatch",
  );
  const { data: obs, sha256: observationSha } = readRegularJsonWithDigest(outDir, "observation.json", "observation.json");
  requireCondition(
    obs.schema === "evolve.ci.observation.v1" &&
      oid(obs.base, "observation base") === base &&
      oid(obs.head, "observation head") === head &&
      oid(obs.base_tree, "observation base_tree") === baseTree &&
      oid(obs.head_tree, "observation head_tree") === tree &&
      obs.key === preflight.key &&
      obs.mode === preflight.mode &&
      obs.workload === preflight.workload,
    "Observation identity mismatch",
  );
  requireCondition(
    isObj(obs.subject) &&
      obs.subject.schema === "evolve.ci.subject.v1" &&
      hex64(obs.subject.sha256, "observation.subject.sha256") === hex64(subjectSha, "subjectSha") &&
      isObj(obs.receipt) &&
      obs.receipt.schema === "evolve.ci.receipt.v1" &&
      hex64(obs.receipt.sha256, "observation.receipt.sha256") === hex64(receiptSha, "receiptSha") &&
      isObj(obs.measurement) &&
      obs.measurement.schema === "evolve.bench.paired.v2" &&
      hex64(obs.measurement.sha256, "observation.measurement.sha256") === measurementSha,
    "Observation digest binding mismatch",
  );
  return { observation: obs, observationSha, measurementSha };
}

export function verifyGateEvidence(outDir, { base, head, tree, baseTree, preflight, policySha256, deadline }) {
  const { receipt, receiptSha, afterProofManifestSha } = validateTransportReceipt(outDir, {
    base,
    head,
    tree,
    baseTree,
    preflight,
    policySha256,
    deadline,
  });
  const { subjectSha } = validateSubject(outDir, {
    base,
    head,
    tree,
    baseTree,
    preflight,
    policySha256,
    deadline,
    receipt,
  });
  const { observationSha, measurementSha } = validateObservation(outDir, {
    base,
    head,
    tree,
    baseTree,
    preflight,
    receipt,
    receiptSha,
    subjectSha,
  });
  return {
    receipt,
    receiptSha,
    subjectSha,
    observationSha,
    measurementSha,
    afterProofManifestSha,
    packageSha256: hex64(receipt.provider.package_sha256, "provider.package_sha256"),
    targetSha256: hex64(receipt.target.sha256, "target.sha256"),
    law: hex64(receipt.registry.law, "registry.law"),
  };
}
