import fs from "node:fs";
import path from "node:path";
import { oid, positiveInt, requireCondition } from "./verify-common.mjs";
import { hex64, isObj, sha256Hex } from "./verify-evidence.mjs";

export const MAX_PROOF_MANIFEST_BYTES = 1024 * 1024;
export const MAX_EVIDENCE_JSON_BYTES = 4 * 1024 * 1024;
export const MAX_EXPORT_TOTAL_BYTES = 16 * 1024 * 1024;
export const EXPORT_MANIFEST_NAME = "manifest.sha256";

const EXPORT_FILE_SPECS = [
  { relPath: "subject.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "receipt.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "observation.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "measurement.json", maxBytes: MAX_EVIDENCE_JSON_BYTES },
  { relPath: "before/proof-hashes.txt", maxBytes: MAX_PROOF_MANIFEST_BYTES },
  { relPath: "after/proof-hashes.txt", maxBytes: MAX_PROOF_MANIFEST_BYTES },
];

const DISALLOWED_CREDENTIAL_PATTERNS = [
  /AUTHORIZATION:\s*basic\s+[A-Za-z0-9+/=]+/i,
  /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}\b/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
];

const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

function assertNoCredentials(text, label) {
  for (const pattern of DISALLOWED_CREDENTIAL_PATTERNS) {
    requireCondition(!pattern.test(text), `Disallowed credential pattern in exported ${label}`);
  }
}

export function resolveExportDestination(rawDest, { repoDir, workRoot = null } = {}) {
  requireCondition(typeof rawDest === "string" && rawDest.length > 0, "Missing evidence export directory");
  requireCondition(!/[\0\r\n]/.test(rawDest), "Invalid control characters in evidence export directory");
  let cleanDest = rawDest;
  while (cleanDest.length > 1 && cleanDest.endsWith(path.sep)) {
    cleanDest = cleanDest.slice(0, -1);
  }
  requireCondition(cleanDest.length > 0 && cleanDest !== "/", "Invalid evidence export directory");
  requireCondition(path.isAbsolute(cleanDest), "Evidence export directory must be an absolute path");
  requireCondition(
    !cleanDest.split(path.sep).some((seg) => seg === "." || seg === ".."),
    "Evidence export directory must not contain relative segments",
  );

  const parentDir = path.dirname(cleanDest);
  let parentStat;
  try {
    parentStat = fs.lstatSync(parentDir);
  } catch {
    throw new Error("Missing parent directory for evidence export destination");
  }
  requireCondition(
    !parentStat.isSymbolicLink() && parentStat.isDirectory(),
    "Invalid parent directory for evidence export destination",
  );
  const realParent = fs.realpathSync(parentDir);
  const targetName = path.basename(cleanDest);
  requireCondition(targetName && targetName !== "." && targetName !== "..", "Invalid evidence export directory name");
  const resolvedDest = path.join(realParent, targetName);

  let targetExists = false;
  try {
    const destStat = fs.lstatSync(cleanDest);
    requireCondition(
      !destStat.isSymbolicLink() && destStat.isDirectory(),
      "Evidence export destination must be a non-symlink directory",
    );
    if (typeof process.geteuid === "function") {
      requireCondition(destStat.uid === process.geteuid(), "Evidence export destination owner mismatch");
    }
    const existingEntries = fs.readdirSync(resolvedDest);
    requireCondition(
      existingEntries.length === 0,
      "Evidence export destination already exists and is not empty",
    );
    targetExists = true;
  } catch (err) {
    if (err?.code !== "ENOENT") {
      throw err;
    }
  }

  if (repoDir) {
    const realRepo = fs.realpathSync(repoDir);
    requireCondition(
      resolvedDest !== realRepo && !resolvedDest.startsWith(`${realRepo}${path.sep}`),
      "Evidence export directory must be outside repository",
    );
    requireCondition(
      !realRepo.startsWith(`${resolvedDest}${path.sep}`),
      "Evidence export directory must not contain repository",
    );
  }

  if (workRoot) {
    const realWork = fs.realpathSync(workRoot);
    requireCondition(
      resolvedDest !== realWork &&
        !resolvedDest.startsWith(`${realWork}${path.sep}`) &&
        !realWork.startsWith(`${resolvedDest}${path.sep}`),
      "Evidence export directory must not overlap temporary verification area",
    );
  }

  return { cleanDest, realParent, resolvedDest, targetExists };
}

function readBoundedRegularFile(rootDir, relPath, maxBytes) {
  const resolvedRoot = fs.realpathSync(rootDir);
  const parts = relPath.split("/").filter(Boolean);
  requireCondition(parts.length > 0, `Invalid relative path: ${relPath}`);
  let current = resolvedRoot;
  for (let i = 0; i < parts.length; i += 1) {
    current = path.join(current, parts[i]);
    let st;
    try {
      st = fs.lstatSync(current);
    } catch {
      throw new Error(`Missing required evidence file: ${relPath}`);
    }
    requireCondition(!st.isSymbolicLink(), `Symlink disallowed in evidence path: ${relPath}`);
    if (i < parts.length - 1) {
      requireCondition(st.isDirectory(), `Expected directory along evidence path: ${relPath}`);
    } else {
      requireCondition(st.isFile(), `Expected regular file at evidence path: ${relPath}`);
    }
  }

  const fd = fs.openSync(current, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const st = fs.fstatSync(fd);
    requireCondition(st.isFile(), `Expected regular file at evidence path: ${relPath}`);
    requireCondition(st.size > 0, `Empty evidence file: ${relPath}`);
    requireCondition(st.size <= maxBytes, `Oversized evidence file (${st.size} > ${maxBytes}): ${relPath}`);
    const chunks = [];
    const chunk = Buffer.allocUnsafe(65536);
    let total = 0;
    for (;;) {
      const n = fs.readSync(fd, chunk, 0, chunk.length, total);
      if (n === 0) {
        break;
      }
      total += n;
      requireCondition(total <= maxBytes, `Oversized evidence file (>${maxBytes}): ${relPath}`);
      chunks.push(Buffer.from(chunk.subarray(0, n)));
    }
    requireCondition(total > 0, `Empty evidence file: ${relPath}`);
    const buf = Buffer.concat(chunks, total);
    assertNoCredentials(buf.toString("utf8"), relPath);
    return { buf, sha256: sha256Hex(buf) };
  } finally {
    fs.closeSync(fd);
  }
}

function parseAndVerifyProofManifest(rawBuf, expectedProofSha256, expectedVerdictSha256, label) {
  const raw = rawBuf.toString("utf8");
  requireCondition(raw.length > 0 && raw.endsWith("\n"), `Invalid ${label}`);
  const byNorm = new Map();
  for (const line of raw.slice(0, -1).split("\n")) {
    const m = /^([0-9a-f]{64})  ([^\r\n]+)$/.exec(line);
    requireCondition(m !== null, `Invalid line in ${label}`);
    const rel = m[2].startsWith("bazel-out/k8-fastbuild/bin/") ? m[2].slice(27) : m[2];
    const parts = rel.split("/");
    requireCondition(
      rel && !rel.startsWith("/") && !parts.some((p) => p === "" || p === "." || p === "..") && !byNorm.has(rel),
      `Invalid entry in ${label}`,
    );
    byNorm.set(rel, m[1]);
  }
  requireCondition(byNorm.get("entry/entry.verdict") === expectedVerdictSha256, `Verdict mismatch in ${label}`);
  const canonical = [...byNorm.entries()]
    .sort((a, b) => cmpAscii(a[0], b[0]))
    .map(([k, v]) => `${v}  ${k}\n`)
    .join("");
  const canonicalSha = sha256Hex(Buffer.from(canonical, "utf8"));
  requireCondition(canonicalSha === expectedProofSha256, `Canonical proof digest mismatch in ${label}`);
}

export function captureVerifiedEvidenceBundle(
  outDir,
  { base, head, baseTree, headTree, preflight, policySha256, deadline, evidenceOutputs, receipt },
) {
  requireCondition(isObj(evidenceOutputs), "Missing derived evidence outputs for export");
  requireCondition(isObj(receipt), "Missing receipt for export");
  const expectedDeadline = positiveInt(deadline, "deadline");
  const expectedPolicySha = hex64(policySha256, "policySha256");

  const files = new Map();
  let totalBytes = 0;
  for (const spec of EXPORT_FILE_SPECS) {
    const item = readBoundedRegularFile(outDir, spec.relPath, spec.maxBytes);
    totalBytes += item.buf.length;
    requireCondition(
      totalBytes <= MAX_EXPORT_TOTAL_BYTES,
      `Exported evidence bundle exceeds total limit (${totalBytes} > ${MAX_EXPORT_TOTAL_BYTES})`,
    );
    files.set(spec.relPath, item);
  }

  const subjectItem = files.get("subject.json");
  const receiptItem = files.get("receipt.json");
  const observationItem = files.get("observation.json");
  const measurementItem = files.get("measurement.json");
  const beforeProofItem = files.get("before/proof-hashes.txt");
  const afterProofItem = files.get("after/proof-hashes.txt");

  requireCondition(
    subjectItem.sha256 === hex64(evidenceOutputs.subject_sha256, "evidenceOutputs.subject_sha256"),
    "Substituted subject.json detected before export",
  );
  requireCondition(
    receiptItem.sha256 === hex64(evidenceOutputs.receipt_sha256, "evidenceOutputs.receipt_sha256"),
    "Substituted receipt.json detected before export",
  );
  requireCondition(
    observationItem.sha256 === hex64(evidenceOutputs.observation_sha256, "evidenceOutputs.observation_sha256"),
    "Substituted observation.json detected before export",
  );
  requireCondition(
    measurementItem.sha256 === hex64(evidenceOutputs.measurement_sha256, "evidenceOutputs.measurement_sha256"),
    "Substituted measurement.json detected before export",
  );
  requireCondition(
    afterProofItem.sha256 === hex64(evidenceOutputs.proof_manifest_sha256, "evidenceOutputs.proof_manifest_sha256"),
    "Substituted after/proof-hashes.txt detected before export",
  );

  parseAndVerifyProofManifest(
    beforeProofItem.buf,
    hex64(receipt.proof?.before_sha256, "receipt.proof.before_sha256"),
    hex64(receipt.proof?.before_verdict_sha256, "receipt.proof.before_verdict_sha256"),
    "before/proof-hashes.txt",
  );
  parseAndVerifyProofManifest(
    afterProofItem.buf,
    hex64(evidenceOutputs.proof, "evidenceOutputs.proof"),
    hex64(evidenceOutputs.artifact, "evidenceOutputs.artifact"),
    "after/proof-hashes.txt",
  );

  const parsedSubject = JSON.parse(subjectItem.buf.toString("utf8"));
  const parsedReceipt = JSON.parse(receiptItem.buf.toString("utf8"));
  const parsedObservation = JSON.parse(observationItem.buf.toString("utf8"));
  const parsedMeasurement = JSON.parse(measurementItem.buf.toString("utf8"));
  requireCondition(
    isObj(parsedSubject) && isObj(parsedReceipt) && isObj(parsedObservation) && isObj(parsedMeasurement),
    "Invalid JSON structure in exported evidence",
  );

  requireCondition(
    parsedReceipt.schema === "evolve.ci.receipt.v1" &&
      oid(parsedReceipt.base, "receipt.base") === base &&
      oid(parsedReceipt.head, "receipt.head") === head &&
      oid(parsedReceipt.base_tree, "receipt.base_tree") === baseTree &&
      oid(parsedReceipt.tree, "receipt.tree") === headTree &&
      parsedReceipt.key === preflight.key &&
      parsedReceipt.target?.workload === preflight.workload &&
      parsedReceipt.target?.policy_sha256 === expectedPolicySha &&
      positiveInt(parsedReceipt.build?.deadline_epoch, "receipt.build.deadline_epoch") === expectedDeadline &&
      positiveInt(parsedReceipt.benchmark?.deadline_epoch, "receipt.benchmark.deadline_epoch") === expectedDeadline &&
      parsedReceipt.registry?.member === evidenceOutputs.member &&
      parsedReceipt.registry?.law === evidenceOutputs.law &&
      parsedReceipt.registry?.proof === evidenceOutputs.proof &&
      parsedReceipt.registry?.artifact === evidenceOutputs.artifact &&
      parsedReceipt.registry?.requires_key === evidenceOutputs.requires_key &&
      parsedReceipt.provider?.package_sha256 === evidenceOutputs.package_sha256 &&
      parsedReceipt.target?.sha256 === evidenceOutputs.target_sha256 &&
      parsedReceipt.benchmark?.measurement_sha256 === measurementItem.sha256,
    "Exported receipt binding mismatch",
  );
  requireCondition(
    parsedSubject.schema === "evolve.ci.subject.v1" &&
      oid(parsedSubject.base, "subject.base") === base &&
      oid(parsedSubject.head, "subject.head") === head &&
      oid(parsedSubject.base_tree, "subject.base_tree") === baseTree &&
      oid(parsedSubject.head_tree, "subject.head_tree") === headTree &&
      parsedSubject.key === preflight.key &&
      positiveInt(parsedSubject.deadline_epoch, "subject.deadline_epoch") === expectedDeadline &&
      parsedSubject.policy?.sha256 === expectedPolicySha &&
      parsedSubject.workload?.policy_sha256 === expectedPolicySha,
    "Exported subject binding mismatch",
  );
  requireCondition(
    parsedObservation.schema === "evolve.ci.observation.v1" &&
      oid(parsedObservation.base, "observation.base") === base &&
      oid(parsedObservation.head, "observation.head") === head &&
      oid(parsedObservation.base_tree, "observation.base_tree") === baseTree &&
      oid(parsedObservation.head_tree, "observation.head_tree") === headTree &&
      parsedObservation.key === preflight.key &&
      parsedObservation.workload === preflight.workload &&
      parsedObservation.subject?.sha256 === subjectItem.sha256 &&
      parsedObservation.receipt?.sha256 === receiptItem.sha256 &&
      parsedObservation.measurement?.sha256 === measurementItem.sha256,
    "Exported observation binding mismatch",
  );
  requireCondition(
    parsedMeasurement.schema === "evolve.bench.paired.v2",
    "Exported measurement schema mismatch",
  );

  const manifestLines = [...files.entries()]
    .sort((a, b) => cmpAscii(a[0], b[0]))
    .map(([relPath, item]) => `${item.sha256}  ${relPath}\n`)
    .join("");
  const manifestBuf = Buffer.from(manifestLines, "utf8");
  const manifestSha256 = sha256Hex(manifestBuf);

  return {
    files,
    manifestBuf,
    manifestSha256,
    totalBytes,
  };
}

function writeExclusiveFile(filePath, buf, mode = 0o600) {
  const fd = fs.openSync(
    filePath,
    fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | fs.constants.O_NOFOLLOW,
    mode,
  );
  try {
    let off = 0;
    while (off < buf.length) {
      off += fs.writeSync(fd, buf, off, buf.length - off);
    }
  } finally {
    fs.closeSync(fd);
  }
}

export function writeVerifiedEvidenceBundle(destRaw, bundle, { repoDir } = {}) {
  requireCondition(
    bundle && bundle.files instanceof Map && Buffer.isBuffer(bundle.manifestBuf),
    "Invalid verified evidence bundle",
  );
  const { realParent, resolvedDest } = resolveExportDestination(destRaw, { repoDir });
  const stageDir = fs.mkdtempSync(path.join(realParent, ".evolve-evidence-stage-"));
  let committed = false;
  try {
    fs.chmodSync(stageDir, 0o700);
    fs.mkdirSync(path.join(stageDir, "before"), { mode: 0o700 });
    fs.mkdirSync(path.join(stageDir, "after"), { mode: 0o700 });
    const exportedFiles = {};
    for (const spec of EXPORT_FILE_SPECS) {
      const item = bundle.files.get(spec.relPath);
      requireCondition(item && Buffer.isBuffer(item.buf), `Missing captured evidence file: ${spec.relPath}`);
      requireCondition(sha256Hex(item.buf) === item.sha256, `Corrupted captured evidence buffer: ${spec.relPath}`);
      writeExclusiveFile(path.join(stageDir, spec.relPath), item.buf, 0o600);
      exportedFiles[spec.relPath] = item.sha256;
    }
    requireCondition(
      sha256Hex(bundle.manifestBuf) === bundle.manifestSha256,
      "Corrupted captured manifest buffer",
    );
    writeExclusiveFile(path.join(stageDir, EXPORT_MANIFEST_NAME), bundle.manifestBuf, 0o600);

    resolveExportDestination(destRaw, { repoDir });
    fs.renameSync(stageDir, resolvedDest);
    committed = true;

    return {
      exportDir: resolvedDest,
      manifestPath: path.join(resolvedDest, EXPORT_MANIFEST_NAME),
      manifestSha256: bundle.manifestSha256,
      files: exportedFiles,
    };
  } finally {
    if (!committed) {
      fs.rmSync(stageDir, { recursive: true, force: true });
    }
  }
}
