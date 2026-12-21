import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { positiveInt, requireCondition } from "./verify-common.mjs";

const sha256Buf = (buf) => createHash("sha256").update(buf).digest("hex");

function readRegularFileSha256(filePath, label) {
  let st;
  try {
    st = fs.lstatSync(filePath);
  } catch {
    throw new Error(`Missing ${label}: ${filePath}`);
  }
  requireCondition(!st.isSymbolicLink() && st.isFile(), `Invalid ${label}: ${filePath}`);
  const fd = fs.openSync(filePath, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const fst = fs.fstatSync(fd);
    requireCondition(fst.isFile() && fst.size > 0, `Empty or invalid ${label}: ${filePath}`);
    const h = createHash("sha256");
    const chunk = Buffer.allocUnsafe(65536);
    let pos = 0;
    for (;;) {
      const n = fs.readSync(fd, chunk, 0, chunk.length, pos);
      if (n === 0) break;
      pos += n;
      h.update(chunk.subarray(0, n));
    }
    return h.digest("hex");
  } finally {
    fs.closeSync(fd);
  }
}

function readSmallOutputFile(filePath, label) {
  let st;
  try {
    st = fs.lstatSync(filePath);
  } catch {
    throw new Error(`Missing ${label}: ${filePath}`);
  }
  requireCondition(!st.isSymbolicLink() && st.isFile(), `Invalid ${label}: ${filePath}`);
  const fd = fs.openSync(filePath, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const fst = fs.fstatSync(fd);
    requireCondition(fst.isFile() && fst.size <= 1024 * 1024, `Oversized ${label}: ${filePath}`);
    const buf = Buffer.allocUnsafe(fst.size);
    let off = 0;
    while (off < fst.size) {
      const n = fs.readSync(fd, buf, off, fst.size - off, off);
      if (n === 0) break;
      off += n;
    }
    return buf.subarray(0, off);
  } finally {
    fs.closeSync(fd);
  }
}

function writeExclusiveFile(filePath, buf) {
  const fd = fs.openSync(
    filePath,
    fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | fs.constants.O_NOFOLLOW,
    0o600,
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

export function buildAuthorityBenignInput() {
  const buf = Buffer.alloc(272);
  const times = [100n, 110n, 120n, 130n, 140n, 700n];
  for (let i = 0; i < times.length; i += 1) {
    buf.writeBigUInt64LE(times[i], i * 8);
  }
  buf.fill(0x11, 48, 80);
  buf.fill(0x22, 80, 112);
  buf.fill(0x33, 112, 144);
  buf.fill(0x44, 144, 176);
  buf.fill(0x44, 176, 208);
  buf.fill(0x55, 208, 240);
  buf.fill(0x55, 240, 272);
  return buf;
}

export function buildObjectiveBenignInput() {
  const buf = Buffer.alloc(48);
  const pairs = [100n, 50n, 100n, 50n, 100n, 50n];
  for (let i = 0; i < pairs.length; i += 1) {
    buf.writeBigUInt64LE(pairs[i], i * 8);
  }
  return buf;
}

export function differentSha256(sha256) {
  requireCondition(typeof sha256 === "string" && /^[0-9a-f]{64}$/.test(sha256), "Invalid SHA256 digest");
  const head = sha256[0] === "0" ? "1" : "0";
  return `${head}${sha256.slice(1)}`;
}

function runSandboxCli(sandboxExecPath, args, { cwd, timeoutMs, bwrapPath = null }) {
  return spawnSync(process.execPath, [sandboxExecPath, ...args], {
    cwd,
    env: bwrapPath !== null ? { EVOLVE_BWRAP_BIN: bwrapPath } : {},
    encoding: "utf8",
    timeout: timeoutMs,
    killSignal: "SIGKILL",
    maxBuffer: 1024 * 1024,
  });
}

export function qualifyBinaryInSandbox({
  sandboxExecPath,
  binPath,
  expectedSha256,
  inputBuf,
  expectedStdoutBuf,
  workDir,
  timeoutSeconds = 10,
  label = "binary",
  bwrapPath = null,
}) {
  readRegularFileSha256(sandboxExecPath, "sandbox_exec.mjs");
  const actualSha = readRegularFileSha256(binPath, `${label} binary`);
  requireCondition(actualSha === expectedSha256, `${label} binary SHA256 mismatch`);
  requireCondition(
    Number.isSafeInteger(timeoutSeconds) && timeoutSeconds >= 1 && timeoutSeconds <= 10,
    "Invalid sandbox qualification timeout",
  );

  const inPath = path.join(workDir, `${label}.in`);
  const outPath = path.join(workDir, `${label}.out`);
  const errPath = path.join(workDir, `${label}.err`);
  const badOutPath = path.join(workDir, `${label}-bad.out`);
  const badErrPath = path.join(workDir, `${label}-bad.err`);
  writeExclusiveFile(inPath, inputBuf);

  const procTimeoutMs = (timeoutSeconds + 3) * 1000;
  const goodRes = runSandboxCli(
    sandboxExecPath,
    [
      "run",
      "--binary",
      binPath,
      "--expected-sha256",
      expectedSha256,
      "--input",
      inPath,
      "--stdout",
      outPath,
      "--stderr",
      errPath,
      "--timeout",
      String(timeoutSeconds),
      "--label",
      label,
    ],
    { cwd: workDir, timeoutMs: procTimeoutMs, bwrapPath },
  );
  if (goodRes.error) {
    throw new Error(`Sandbox execution failed for ${label}: ${goodRes.error.message}`);
  }
  requireCondition(
    goodRes.status === 0,
    `Sandbox execution failed for ${label} (status=${goodRes.status}): ${(goodRes.stderr || "").trim()}`,
  );

  const actualOut = readSmallOutputFile(outPath, `${label} stdout`);
  const actualErr = readSmallOutputFile(errPath, `${label} stderr`);
  requireCondition(
    actualOut.equals(expectedStdoutBuf),
    `Sandbox output mismatch for ${label}: got ${actualOut.toString("hex")}, expected ${expectedStdoutBuf.toString("hex")}`,
  );
  requireCondition(actualErr.length === 0, `Unexpected stderr output from ${label} in sandbox`);

  const wrongSha = differentSha256(expectedSha256);
  const badRes = runSandboxCli(
    sandboxExecPath,
    [
      "run",
      "--binary",
      binPath,
      "--expected-sha256",
      wrongSha,
      "--input",
      inPath,
      "--stdout",
      badOutPath,
      "--stderr",
      badErrPath,
      "--timeout",
      String(timeoutSeconds),
      "--label",
      `${label}-bad-digest`,
    ],
    { cwd: workDir, timeoutMs: procTimeoutMs, bwrapPath },
  );
  if (badRes.error) {
    throw new Error(`Sandbox digest-mismatch check errored for ${label}: ${badRes.error.message}`);
  }
  requireCondition(badRes.status !== 0, `Sandbox unexpectedly accepted mismatched digest for ${label}`);
  requireCondition(
    !fs.existsSync(badOutPath) && !fs.existsSync(badErrPath),
    `Sandbox wrote output files despite mismatched digest for ${label}`,
  );
  requireCondition(
    /digest mismatch/i.test(badRes.stderr || ""),
    `Sandbox failed without digest mismatch diagnostic for ${label}: ${(badRes.stderr || "").trim()}`,
  );

  return {
    label,
    sha256: actualSha,
    stdoutSha256: sha256Buf(actualOut),
    rejectedSha256: wrongSha,
  };
}

export function runSandboxQualification({
  sandboxExecPath,
  outDir,
  authPin,
  workDir,
  deadlineEpoch = null,
  nowFn = () => Math.floor(Date.now() / 1000),
  bwrapPath = null,
}) {
  readRegularFileSha256(sandboxExecPath, "sandbox_exec.mjs");
  const resolvedBwrap = bwrapPath !== null ? bwrapPath : (Object.hasOwn(process.env, "EVOLVE_BWRAP_BIN") ? process.env.EVOLVE_BWRAP_BIN : null);
  if (resolvedBwrap !== null) {
    requireCondition(
      typeof resolvedBwrap === "string" && path.isAbsolute(resolvedBwrap),
      `Invalid bwrap path: ${resolvedBwrap}`,
    );
    readRegularFileSha256(resolvedBwrap, "bwrap");
  }
  let stepTimeout = 10;
  if (deadlineEpoch !== null && deadlineEpoch !== undefined) {
    const dl = positiveInt(deadlineEpoch, "deadline");
    const rem = dl - nowFn();
    requireCondition(rem >= 1, "Deadline exceeded before sandbox qualification");
    stepTimeout = Math.min(10, rem);
  }

  const probeRes = runSandboxCli(sandboxExecPath, ["check"], {
    cwd: workDir,
    timeoutMs: (stepTimeout + 3) * 1000,
    bwrapPath: resolvedBwrap,
  });
  if (probeRes.error) {
    throw new Error(`Sandbox probe failed: ${probeRes.error.message}`);
  }
  requireCondition(
    probeRes.status === 0,
    `Sandbox check failed (status=${probeRes.status}): ${(probeRes.stderr || "").trim()}`,
  );

  const authResult = qualifyBinaryInSandbox({
    sandboxExecPath,
    binPath: path.join(outDir, "authority", "evolve"),
    expectedSha256: authPin,
    inputBuf: buildAuthorityBenignInput(),
    expectedStdoutBuf: Buffer.from([0x01]),
    workDir,
    timeoutSeconds: stepTimeout,
    label: "ci-framework-authority",
    bwrapPath: resolvedBwrap,
  });

  const objBinPath = path.join(outDir, "objective", "evolve");
  const objSha = readRegularFileSha256(objBinPath, "objective binary");
  const objResult = qualifyBinaryInSandbox({
    sandboxExecPath,
    binPath: objBinPath,
    expectedSha256: objSha,
    inputBuf: buildObjectiveBenignInput(),
    expectedStdoutBuf: Buffer.from([0x01]),
    workDir,
    timeoutSeconds: stepTimeout,
    label: "ci-framework-objective",
    bwrapPath: resolvedBwrap,
  });

  return { authority: authResult, objective: objResult };
}

function parseCliArgs(argv) {
  const opts = {};
  for (let i = 0; i < argv.length; i += 2) {
    const k = argv[i];
    const v = argv[i + 1];
    if (!k || !k.startsWith("--") || v === undefined) {
      throw new Error(`Invalid argument: ${k ?? ""}`);
    }
    opts[k.slice(2)] = v;
  }
  return opts;
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const opts = parseCliArgs(process.argv.slice(2));
    const res = runSandboxQualification({
      sandboxExecPath: opts["sandbox-exec"],
      outDir: opts["out-dir"],
      authPin: opts["auth-pin"],
      workDir: opts["work-dir"],
      deadlineEpoch: opts.deadline ? positiveInt(opts.deadline, "deadline") : null,
      bwrapPath: Object.hasOwn(opts, "bwrap") ? opts.bwrap : null,
    });
    process.stdout.write(`${JSON.stringify(res)}\n`);
  } catch (err) {
    process.stderr.write(`${err?.message || String(err)}\n`);
    process.exit(1);
  }
}
