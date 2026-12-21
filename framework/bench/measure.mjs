import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  accessSync,
  chmodSync,
  closeSync,
  constants,
  fstatSync,
  lstatSync,
  mkdtempSync,
  openSync,
  readFileSync,
  readSync,
  realpathSync,
  rmSync,
  statSync,
  writeFileSync,
  writeSync,
} from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const MAX_TIMEOUT_S = 10;
const MAX_INPUT_BYTES = 20_000_000;
const MAX_OUTPUT_BYTES = 20_000_000;
const MAX_PAIR_COUNT = 100;
const CHUNK_BYTES = 1_048_576;

function fail(msg) {
  process.stderr.write(`${msg}\n`);
  process.exit(1);
}

function parseArgs(argv) {
  const opts = {
    baseline: null,
    candidate: null,
    input: null,
    workloadId: 'custom-stdin',
    workloadMeta: null,
    warmup: 1,
    trials: 3,
    timeout: MAX_TIMEOUT_S,
    deadline: 0,
    maxInputBytes: MAX_INPUT_BYTES,
    tmpDir: process.env.BENCH_TMP || process.env.TMPDIR || '/tmp',
    out: null,
  };
  const take = (i, flag) => {
    if (i + 1 >= argv.length) {
      fail(`${flag} requires a value`);
    }
    return argv[i + 1];
  };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    if (k === '--baseline') { opts.baseline = take(i, k); i += 1; }
    else if (k === '--candidate') { opts.candidate = take(i, k); i += 1; }
    else if (k === '--input') { opts.input = take(i, k); i += 1; }
    else if (k === '--workload-id') { opts.workloadId = take(i, k); i += 1; }
    else if (k === '--workload-meta') { opts.workloadMeta = take(i, k); i += 1; }
    else if (k === '--warmup') { opts.warmup = Number(take(i, k)); i += 1; }
    else if (k === '--trials') { opts.trials = Number(take(i, k)); i += 1; }
    else if (k === '--timeout') { opts.timeout = Number(take(i, k)); i += 1; }
    else if (k === '--deadline') { opts.deadline = Number(take(i, k)); i += 1; }
    else if (k === '--max-input-bytes') { opts.maxInputBytes = Number(take(i, k)); i += 1; }
    else if (k === '--tmp-dir') { opts.tmpDir = take(i, k); i += 1; }
    else if (k === '--out') { opts.out = take(i, k); i += 1; }
    else { fail(`unknown argument: ${k}`); }
  }
  if (!opts.baseline || !opts.candidate || !opts.input) {
    fail('--baseline, --candidate, and --input are required');
  }
  if (!Number.isInteger(opts.warmup) || opts.warmup < 0 || opts.warmup > MAX_PAIR_COUNT) {
    fail('invalid warmup');
  }
  if (!Number.isInteger(opts.trials) || opts.trials < 1 || opts.trials > MAX_PAIR_COUNT) {
    fail('invalid trials');
  }
  if (!Number.isFinite(opts.timeout) || opts.timeout <= 0 || opts.timeout > MAX_TIMEOUT_S) {
    fail('invalid timeout');
  }
  if (!Number.isFinite(opts.deadline) || opts.deadline < 0) {
    fail('invalid deadline');
  }
  if (!Number.isInteger(opts.maxInputBytes) || opts.maxInputBytes <= 0 || opts.maxInputBytes > MAX_INPUT_BYTES) {
    fail('invalid max-input-bytes');
  }
  let tmpStat;
  try {
    tmpStat = statSync(opts.tmpDir);
  } catch {
    fail(`invalid tmp-dir: ${opts.tmpDir}`);
  }
  if (!tmpStat.isDirectory()) {
    fail(`invalid tmp-dir: ${opts.tmpDir}`);
  }
  return opts;
}

function hashOpenFd(fd) {
  const h = createHash('sha256');
  const buf = Buffer.allocUnsafe(CHUNK_BYTES);
  let pos = 0;
  while (true) {
    const n = readSync(fd, buf, 0, buf.length, pos);
    if (n === 0) break;
    pos += n;
    h.update(buf.subarray(0, n));
  }
  return h.digest('hex');
}

function checkBinary(binPath, label) {
  let lst;
  try {
    lst = lstatSync(binPath);
  } catch {
    fail(`invalid ${label} executable: ${binPath}`);
  }
  if (lst.isSymbolicLink() || !lst.isFile()) {
    fail(`invalid ${label} executable: ${binPath}`);
  }
  try {
    accessSync(binPath, constants.X_OK);
  } catch {
    fail(`invalid ${label} executable: ${binPath}`);
  }
  const resolved = realpathSync(binPath);
  const fd = openSync(resolved, 'r');
  try {
    const st = fstatSync(fd, { bigint: true });
    if (!st.isFile()) {
      fail(`invalid ${label} executable: ${binPath}`);
    }
    accessSync(resolved, constants.X_OK);
    const sha256 = hashOpenFd(fd);
    return {
      resolved,
      sha256,
      dev: st.dev,
      ino: st.ino,
      size: st.size,
      mtimeNs: st.mtimeNs,
    };
  } finally {
    closeSync(fd);
  }
}

function verifyPinnedBinary(binInfo, label) {
  let lst;
  try {
    lst = lstatSync(binInfo.resolved, { bigint: true });
  } catch {
    fail(`missing pinned ${label} executable`);
  }
  if (
    lst.isSymbolicLink() ||
    !lst.isFile() ||
    lst.dev !== binInfo.dev ||
    lst.ino !== binInfo.ino ||
    lst.size !== binInfo.size ||
    lst.mtimeNs !== binInfo.mtimeNs
  ) {
    fail(`${label} executable identity changed during run`);
  }
}

function verifyBinaryDigest(binInfo, label) {
  verifyPinnedBinary(binInfo, label);
  const fd = openSync(binInfo.resolved, 'r');
  try {
    if (hashOpenFd(fd) !== binInfo.sha256) {
      fail(`${label} executable digest changed during run`);
    }
  } finally {
    closeSync(fd);
  }
}

function stageReadonlyInput(src, scratch, maxBytes) {
  let lst;
  try {
    lst = lstatSync(src);
  } catch {
    fail(`missing input file: ${src}`);
  }
  if (lst.isSymbolicLink() || !lst.isFile()) {
    fail(`missing input file: ${src}`);
  }
  const roPath = path.join(scratch, 'input.bin');
  const h = createHash('sha256');
  const buf = Buffer.allocUnsafe(CHUNK_BYTES);
  const inFd = openSync(src, 'r');
  let outFd = -1;
  let total = 0;
  try {
    const st = fstatSync(inFd);
    if (!st.isFile()) {
      fail(`missing input file: ${src}`);
    }
    outFd = openSync(roPath, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL, 0o600);
    while (true) {
      const n = readSync(inFd, buf, 0, buf.length, null);
      if (n === 0) break;
      total += n;
      if (total >= maxBytes) {
        fail(`input reaches or exceeds limit (${maxBytes} bytes)`);
      }
      h.update(buf.subarray(0, n));
      let off = 0;
      while (off < n) {
        off += writeSync(outFd, buf, off, n - off);
      }
    }
  } finally {
    closeSync(inFd);
    if (outFd !== -1) {
      closeSync(outFd);
    }
  }
  if (total === 0) {
    fail('input file is empty');
  }
  chmodSync(roPath, 0o444);
  return { roPath, sha256: h.digest('hex'), bytes: total };
}

function readWorkloadMeta(metaPath, inputInfo) {
  if (!metaPath) return {};
  let lst;
  try {
    lst = lstatSync(metaPath);
  } catch {
    fail(`missing workload metadata: ${metaPath}`);
  }
  if (lst.isSymbolicLink() || !lst.isFile()) {
    fail(`invalid workload metadata: ${metaPath}`);
  }
  const meta = JSON.parse(readFileSync(metaPath, 'utf8'));
  if (!meta || typeof meta !== 'object' || Array.isArray(meta)) {
    fail('invalid workload metadata object');
  }
  if (meta.input_sha256 !== undefined && meta.input_sha256 !== inputInfo.sha256) {
    fail('input sha256 mismatch against workload metadata');
  }
  if (meta.input_bytes !== undefined && meta.input_bytes !== inputInfo.bytes) {
    fail('input byte length mismatch against workload metadata');
  }
  return meta;
}

function runChecked(binInfo, label, roInput, scratch, timeoutS, deadlineNs, refStdout) {
  verifyPinnedBinary(binInfo, label);
  const remNs = deadlineNs - process.hrtime.bigint();
  if (remNs <= 0n) {
    fail(`harness deadline exceeded before ${label}`);
  }
  const stepTimeoutMs = Math.floor(Math.min(timeoutS * 1000, Number(remNs) / 1e6));
  if (stepTimeoutMs < 1) {
    fail(`harness deadline exceeded before ${label}`);
  }
  const cwd = mkdtempSync(path.join(scratch, 'run-'));
  const inFd = openSync(roInput, 'r');
  let res;
  let t0;
  let t1;
  try {
    t0 = process.hrtime.bigint();
    res = spawnSync(binInfo.resolved, [], {
      cwd,
      env: {},
      stdio: [inFd, 'pipe', 'pipe'],
      timeout: stepTimeoutMs,
      killSignal: 'SIGKILL',
      maxBuffer: MAX_OUTPUT_BYTES,
    });
    t1 = process.hrtime.bigint();
  } finally {
    closeSync(inFd);
    rmSync(cwd, { recursive: true, force: true });
  }
  if (res.error) {
    if (res.error.code === 'ETIMEDOUT') {
      fail(`${label} timed out`);
    }
    if (res.error.code === 'ENOBUFS') {
      fail(`${label} output exceeded limit (${MAX_OUTPUT_BYTES} bytes)`);
    }
    fail(`${label} failed: ${res.error.message}`);
  }
  if (res.signal !== null) {
    fail(`${label} terminated by signal ${res.signal}`);
  }
  if (res.status !== 0) {
    fail(`${label} exited with non-zero status ${res.status} (stderr_bytes=${res.stderr.length})`);
  }
  if (t1 > deadlineNs) {
    fail(`harness deadline exceeded during ${label}`);
  }
  const elapsedNs = Number(t1 - t0);
  if (!Number.isSafeInteger(elapsedNs) || elapsedNs <= 0) {
    fail(`${label} produced invalid elapsed time`);
  }
  if (refStdout !== null && !res.stdout.equals(refStdout)) {
    fail(`${label} output mismatch (${res.stdout.length} vs ${refStdout.length} bytes)`);
  }
  return { elapsedNs, stdout: res.stdout, stderrBytes: res.stderr.length };
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const base = checkBinary(opts.baseline, 'baseline');
  const cand = checkBinary(opts.candidate, 'candidate');
  const deadlineS = opts.deadline > 0
    ? opts.deadline
    : 2 * (opts.warmup + opts.trials) * opts.timeout + 5;
  const deadlineNs = process.hrtime.bigint() + BigInt(Math.round(deadlineS * 1e9));

  let inputInfo;
  let wmeta;
  let refStdout = null;
  let baseErrBytes = 0;
  let candErrBytes = 0;
  const trials = [];

  const scratch = mkdtempSync(path.join(opts.tmpDir, 'evolve-bench-'));
  try {
    inputInfo = stageReadonlyInput(opts.input, scratch, opts.maxInputBytes);
    wmeta = readWorkloadMeta(opts.workloadMeta, inputInfo);

    for (let w = 0; w < opts.warmup; w += 1) {
      const bRes = runChecked(base, 'baseline-warmup', inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
      baseErrBytes += bRes.stderrBytes;
      if (refStdout === null) refStdout = bRes.stdout;
      const cRes = runChecked(cand, 'candidate-warmup', inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
      candErrBytes += cRes.stderrBytes;
    }

    for (let pair = 1; pair <= opts.trials; pair += 1) {
      let bRes;
      let cRes;
      if (pair % 2 === 1) {
        bRes = runChecked(base, `baseline-trial-${pair}`, inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
        baseErrBytes += bRes.stderrBytes;
        if (refStdout === null) refStdout = bRes.stdout;
        cRes = runChecked(cand, `candidate-trial-${pair}`, inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
        candErrBytes += cRes.stderrBytes;
      } else {
        cRes = runChecked(cand, `candidate-trial-${pair}`, inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
        candErrBytes += cRes.stderrBytes;
        if (refStdout === null) refStdout = cRes.stdout;
        bRes = runChecked(base, `baseline-trial-${pair}`, inputInfo.roPath, scratch, opts.timeout, deadlineNs, refStdout);
        baseErrBytes += bRes.stderrBytes;
      }
      trials.push({
        pair,
        baseline_ns: bRes.elapsedNs,
        candidate_ns: cRes.elapsedNs,
        baseline_exit: 0,
        candidate_exit: 0,
      });
    }
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }

  verifyBinaryDigest(base, 'baseline');
  verifyBinaryDigest(cand, 'candidate');

  if (refStdout === null) {
    fail('no stdout captured');
  }

  const report = {
    schema: 'evolve.bench.paired.v2',
    target: {
      os: os.type(),
      arch: os.machine(),
      cpus: os.availableParallelism(),
      baseline_sha256: base.sha256,
      candidate_sha256: cand.sha256,
    },
    parameters: {
      warmup_pairs: opts.warmup,
      paired_trials: opts.trials,
      pairing: 'alternating',
      timeout_seconds: opts.timeout,
      deadline_seconds: deadlineS,
      max_input_bytes: opts.maxInputBytes,
    },
    workload: {
      id: wmeta.id ?? opts.workloadId,
      input_sha256: inputInfo.sha256,
      input_bytes: inputInfo.bytes,
      metadata: wmeta,
    },
    diagnostics: {
      exit_codes_ok: true,
      outputs_identical: true,
      result_sha256: createHash('sha256').update(refStdout).digest('hex'),
      result_bytes: refStdout.length,
      baseline_stderr_bytes: baseErrBytes,
      candidate_stderr_bytes: candErrBytes,
    },
    trials,
  };

  const payload = `${JSON.stringify(report, null, 2)}\n`;
  if (opts.out) {
    try {
      const ost = lstatSync(opts.out);
      if (ost.isSymbolicLink() || !ost.isFile()) {
        fail(`invalid output path: ${opts.out}`);
      }
    } catch (err) {
      if (err?.code !== 'ENOENT') {
        throw err;
      }
    }
    writeFileSync(opts.out, payload, 'utf8');
  }
  process.stdout.write(payload);
}

main();
