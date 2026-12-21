import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  accessSync,
  closeSync,
  constants,
  fstatSync,
  lstatSync,
  openSync,
  readlinkSync,
  readSync,
  realpathSync,
  statSync,
  writeSync,
} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const MAX_INPUT_BYTES = 16 * 1024 * 1024;
export const MAX_OUTPUT_BYTES = 16 * 1024 * 1024;
export const MAX_TIMEOUT_S = 10;

const CHUNK_BYTES = 1_048_576;
const REQUIRED_NAMESPACES = ['cgroup', 'ipc', 'mnt', 'net', 'pid', 'uts'];
const TRUSTED_BWRAP_PATHS = ['/usr/bin/bwrap', '/bin/bwrap'];
const PINNED_BWRAP_SHA256 = 'e318903862396f96de3df57264e0158682b952fd3fb53ac23d876413e7b30f71';
const BWRAP_ENV_VAR = 'EVOLVE_BWRAP_BIN';
const TRUSTED_PRLIMIT_PATHS = ['/usr/bin/prlimit', '/bin/prlimit'];
const TRUSTED_TRUE_PATHS = ['/usr/bin/true', '/bin/true'];
const LIB_ROOTS = ['/usr/lib', '/usr/lib64', '/lib', '/lib64'];

let cachedSandbox = null;

function hashOpenFd(fd) {
  const h = createHash('sha256');
  const buf = Buffer.allocUnsafe(CHUNK_BYTES);
  let pos = 0;
  for (;;) {
    const n = readSync(fd, buf, 0, buf.length, pos);
    if (n === 0) break;
    pos += n;
    h.update(buf.subarray(0, n));
  }
  return h.digest('hex');
}

function resolveTrustedSystemBin(candidates, label, { allowSymlink = false, required = true } = {}) {
  for (const p of candidates) {
    let parentStat;
    try {
      parentStat = lstatSync(path.dirname(p));
    } catch {
      continue;
    }
    if (parentStat.isSymbolicLink() || !parentStat.isDirectory() || (parentStat.mode & 0o022) !== 0) {
      continue;
    }
    let lst;
    try {
      lst = lstatSync(p);
    } catch {
      continue;
    }
    if (!allowSymlink && lst.isSymbolicLink()) {
      continue;
    }
    let resolved;
    try {
      resolved = allowSymlink ? realpathSync(p) : p;
      const st = statSync(resolved);
      if (!st.isFile() || (st.mode & 0o022) !== 0) {
        continue;
      }
      accessSync(resolved, constants.X_OK);
    } catch {
      continue;
    }
    return resolved;
  }
  if (required) {
    throw new Error(`required sandbox dependency unavailable: ${label}`);
  }
  return null;
}

function readHostNamespaces() {
  const hostNs = {};
  for (const ns of REQUIRED_NAMESPACES) {
    let target;
    try {
      target = readlinkSync(`/proc/self/ns/${ns}`);
    } catch {
      throw new Error(`host namespace unavailable: ${ns}`);
    }
    const m = /^([a-z]+):\[(\d+)\]$/.exec(target);
    if (!m || m[1] !== ns) {
      throw new Error(`invalid host namespace entry for ${ns}`);
    }
    const inode = Number(m[2]);
    if (!Number.isSafeInteger(inode) || inode <= 0) {
      throw new Error(`invalid host namespace inode for ${ns}`);
    }
    hostNs[`${ns}-namespace`] = inode;
  }
  return hostNs;
}

function buildLibMountArgs() {
  const dirs = [];
  const symlinks = [];
  for (const p of LIB_ROOTS) {
    let st;
    try {
      st = lstatSync(p);
    } catch (err) {
      if (err?.code === 'ENOENT') continue;
      throw err;
    }
    if (!st.isSymbolicLink() && st.isDirectory()) {
      dirs.push('--ro-bind', p, p);
    } else if (st.isSymbolicLink()) {
      const target = readlinkSync(p);
      if (!target || target.includes('\0')) {
        throw new Error(`invalid system library symlink: ${p}`);
      }
      const norm = path.posix.resolve('/', target);
      if (!norm.startsWith('/usr/lib') && !norm.startsWith('/lib')) {
        throw new Error(`unexpected system library symlink target for ${p}: ${target}`);
      }
      symlinks.push('--symlink', target, p);
    }
  }
  if (dirs.length === 0) {
    throw new Error('no system library directories available for sandbox');
  }
  return [...dirs, ...symlinks];
}

function buildBwrapArgs(libArgs, argv0) {
  return [
    '--unshare-all',
    '--unshare-user',
    '--disable-userns',
    '--assert-userns-disabled',
    '--die-with-parent',
    '--new-session',
    '--cap-drop', 'ALL',
    '--clearenv',
    '--hostname', 'evolve-sandbox',
    '--proc', '/proc',
    '--dev', '/dev',
    ...libArgs,
    '--dir', '/work',
    '--dir', '/sandbox',
    '--ro-bind-fd', '4', '/sandbox/evolve',
    '--remount-ro', '/',
    '--chdir', '/work',
    '--json-status-fd', '3',
    '--argv0', argv0,
    '--', '/sandbox/evolve',
  ];
}

function formatSandboxFailure(label, stderrBuf, detail) {
  const raw = Buffer.isBuffer(stderrBuf) ? stderrBuf.toString('utf8').trim() : '';
  const tail = raw ? `: ${raw.slice(0, 400)}` : '';
  return `sandbox isolation failed for ${label}: ${detail}${tail}`;
}

function verifyJsonStatus(statusBuf, hostNs, label, stderrBuf) {
  if (!Buffer.isBuffer(statusBuf) || statusBuf.length === 0) {
    throw new Error(formatSandboxFailure(label, stderrBuf, 'missing sandbox status'));
  }
  const lines = statusBuf.toString('utf8').split('\n').filter((l) => l.length > 0);
  if (lines.length < 2) {
    throw new Error(formatSandboxFailure(label, stderrBuf, 'incomplete sandbox execution'));
  }
  let nsRec = null;
  let exitRec = null;
  for (const line of lines) {
    let obj;
    try {
      obj = JSON.parse(line);
    } catch {
      throw new Error(formatSandboxFailure(label, stderrBuf, 'malformed sandbox status'));
    }
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
      throw new Error(formatSandboxFailure(label, stderrBuf, 'invalid sandbox status entry'));
    }
    if (Object.hasOwn(obj, 'child-pid')) {
      nsRec = obj;
    }
    if (Object.hasOwn(obj, 'exit-code')) {
      exitRec = obj;
    }
  }
  if (!nsRec || !Number.isSafeInteger(nsRec['child-pid']) || nsRec['child-pid'] <= 0) {
    throw new Error(formatSandboxFailure(label, stderrBuf, 'missing sandbox child pid'));
  }
  for (const ns of REQUIRED_NAMESPACES) {
    const key = `${ns}-namespace`;
    const val = nsRec[key];
    if (!Number.isSafeInteger(val) || val <= 0 || val === hostNs[key]) {
      throw new Error(formatSandboxFailure(label, stderrBuf, `namespace not isolated (${ns})`));
    }
  }
  let lastObj;
  try {
    lastObj = JSON.parse(lines[lines.length - 1]);
  } catch {
    throw new Error(formatSandboxFailure(label, stderrBuf, 'malformed terminal status'));
  }
  if (!exitRec || !Object.hasOwn(lastObj, 'exit-code') || !Number.isSafeInteger(lastObj['exit-code']) || lastObj['exit-code'] < 0) {
    throw new Error(formatSandboxFailure(label, stderrBuf, 'missing child exit status'));
  }
  return lastObj['exit-code'];
}

function openVerifiedBinary(binPath, { pin = null, expectedSha256 = null, label = 'executable' } = {}) {
  let lst;
  try {
    lst = lstatSync(binPath);
  } catch {
    throw new Error(`invalid ${label} executable: ${binPath}`);
  }
  if (lst.isSymbolicLink() || !lst.isFile()) {
    throw new Error(`invalid ${label} executable: ${binPath}`);
  }
  try {
    accessSync(binPath, constants.X_OK);
  } catch {
    throw new Error(`invalid ${label} executable: ${binPath}`);
  }
  const fd = openSync(binPath, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const st = fstatSync(fd, { bigint: true });
    if (!st.isFile() || st.size <= 0n || (st.mode & 0o111n) === 0n) {
      throw new Error(`invalid ${label} executable: ${binPath}`);
    }
    if (pin && (
      st.dev !== pin.dev ||
      st.ino !== pin.ino ||
      st.size !== pin.size ||
      st.mtimeNs !== pin.mtimeNs
    )) {
      throw new Error(`${label} executable identity changed during run`);
    }
    if (expectedSha256 !== null && hashOpenFd(fd) !== expectedSha256) {
      throw new Error(`${label} executable digest mismatch`);
    }
    return fd;
  } catch (err) {
    closeSync(fd);
    throw err;
  }
}

function openVerifiedInput(inputPath, label) {
  let lst;
  try {
    lst = lstatSync(inputPath);
  } catch {
    throw new Error(`missing input file for ${label}: ${inputPath}`);
  }
  if (lst.isSymbolicLink() || !lst.isFile()) {
    throw new Error(`invalid input file for ${label}: ${inputPath}`);
  }
  const fd = openSync(inputPath, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const st = fstatSync(fd);
    if (!st.isFile() || st.size < 0 || st.size > MAX_INPUT_BYTES) {
      throw new Error(`invalid input file size for ${label}`);
    }
    return fd;
  } catch (err) {
    closeSync(fd);
    throw err;
  }
}

function verifyPinnedBwrapPath(binPath) {
  if (
    typeof binPath !== 'string' ||
    binPath.length === 0 ||
    !path.isAbsolute(binPath) ||
    binPath.includes('\0') ||
    path.posix.normalize(binPath) !== binPath
  ) {
    throw new Error('invalid bwrap path');
  }
  const resolved = resolveTrustedSystemBin([binPath], 'bwrap');
  const fd = openVerifiedBinary(resolved, { expectedSha256: PINNED_BWRAP_SHA256, label: 'bwrap' });
  closeSync(fd);
  return resolved;
}

function probeSandbox() {
  if (os.type() !== 'Linux' || os.machine() !== 'x86_64') {
    throw new Error(`unsupported sandbox platform: ${os.type()} ${os.machine()}`);
  }
  const hasCustomBwrap = Object.hasOwn(process.env, BWRAP_ENV_VAR);
  const customBwrap = hasCustomBwrap ? process.env[BWRAP_ENV_VAR] : null;
  const bwrapPath = hasCustomBwrap
    ? verifyPinnedBwrapPath(customBwrap)
    : resolveTrustedSystemBin(TRUSTED_BWRAP_PATHS, 'bwrap');
  const prlimitPath = resolveTrustedSystemBin(TRUSTED_PRLIMIT_PATHS, 'prlimit', { required: false });
  if (prlimitPath !== null) {
    const pr = spawnSync(prlimitPath, ['--core=0', `--pid=${process.pid}`], {
      cwd: '/',
      env: {},
      stdio: ['ignore', 'pipe', 'pipe'],
      timeout: 5000,
      killSignal: 'SIGKILL',
    });
    if (pr.error || pr.status !== 0) {
      throw new Error('failed to enforce core dump limit for sandbox');
    }
  }
  const hostNs = readHostNamespaces();
  const libArgs = buildLibMountArgs();
  const truePath = resolveTrustedSystemBin(TRUSTED_TRUE_PATHS, 'true', { allowSymlink: true });
  const trueFd = openVerifiedBinary(truePath, { label: 'sandbox-probe' });
  let res;
  try {
    res = spawnSync(bwrapPath, buildBwrapArgs(libArgs, 'true'), {
      cwd: '/',
      env: {},
      stdio: ['ignore', 'pipe', 'pipe', 'pipe', trueFd],
      timeout: 5000,
      killSignal: 'SIGKILL',
      maxBuffer: 65536,
    });
  } finally {
    closeSync(trueFd);
  }
  if (res.error) {
    throw new Error(`sandbox probe failed: ${res.error.message}`);
  }
  if (res.signal !== null) {
    throw new Error(`sandbox probe terminated by signal ${res.signal}`);
  }
  const exitCode = verifyJsonStatus(res.output[3], hostNs, 'sandbox-probe', res.stderr);
  if (exitCode !== 0 || res.status !== 0) {
    throw new Error(formatSandboxFailure('sandbox-probe', res.stderr, `probe exited ${res.status}`));
  }
  return { bwrapPath, customBwrap, hostNs, libArgs };
}

export function ensureSandboxAvailable() {
  const customBwrap = Object.hasOwn(process.env, BWRAP_ENV_VAR) ? process.env[BWRAP_ENV_VAR] : null;
  if (cachedSandbox === null || cachedSandbox.customBwrap !== customBwrap) {
    cachedSandbox = probeSandbox();
  }
  return cachedSandbox;
}

export function runSandboxedBinary({
  binPath,
  expectedSha256 = null,
  pin = null,
  inputPath,
  timeoutMs,
  maxBuffer = MAX_OUTPUT_BYTES,
  label = 'executable',
}) {
  const cfg = ensureSandboxAvailable();
  if (cfg.customBwrap !== null) {
    verifyPinnedBwrapPath(cfg.bwrapPath);
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs < 1) {
    throw new Error(`invalid timeout for ${label}`);
  }
  if (!Number.isSafeInteger(maxBuffer) || maxBuffer <= 0 || maxBuffer > MAX_OUTPUT_BYTES) {
    throw new Error(`invalid output limit for ${label}`);
  }
  const binFd = openVerifiedBinary(binPath, { pin, expectedSha256, label });
  let inFd = -1;
  let res;
  let startedMs;
  let finishedMs;
  let t0;
  let t1;
  try {
    inFd = openVerifiedInput(inputPath, label);
    const args = buildBwrapArgs(cfg.libArgs, 'evolve');
    startedMs = Date.now();
    t0 = process.hrtime.bigint();
    res = spawnSync(cfg.bwrapPath, args, {
      cwd: '/',
      env: {},
      stdio: [inFd, 'pipe', 'pipe', 'pipe', binFd],
      timeout: Math.floor(timeoutMs),
      killSignal: 'SIGKILL',
      maxBuffer,
    });
    t1 = process.hrtime.bigint();
    finishedMs = Date.now();
  } finally {
    if (inFd !== -1) {
      closeSync(inFd);
    }
    closeSync(binFd);
  }
  if (res.error) {
    if (res.error.code === 'ETIMEDOUT') {
      throw new Error(`${label} timed out`);
    }
    if (res.error.code === 'ENOBUFS') {
      throw new Error(`${label} output exceeded limit (${maxBuffer} bytes)`);
    }
    throw new Error(`${label} failed: ${res.error.message}`);
  }
  if (res.signal !== null) {
    throw new Error(`${label} terminated by signal ${res.signal}`);
  }
  const exitCode = verifyJsonStatus(res.output[3], cfg.hostNs, label, res.stderr);
  if (exitCode !== 0) {
    throw new Error(`${label} exited with non-zero status ${exitCode} (stderr_bytes=${res.stderr.length})`);
  }
  if (res.status !== 0) {
    throw new Error(formatSandboxFailure(label, res.stderr, `unexpected wrapper status ${res.status}`));
  }
  if (res.stdout.length > maxBuffer) {
    throw new Error(`${label} output exceeded limit (${maxBuffer} bytes)`);
  }
  const elapsedNs = Number(t1 - t0);
  if (!Number.isSafeInteger(elapsedNs) || elapsedNs <= 0) {
    throw new Error(`${label} produced invalid elapsed time`);
  }
  return {
    stdout: res.stdout,
    stderr: res.stderr,
    exitCode: 0,
    signal: null,
    startedMs,
    finishedMs,
    elapsedNs,
  };
}

function writeExclusiveNoFollow(filePath, buf) {
  const fd = openSync(filePath, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | constants.O_NOFOLLOW, 0o600);
  try {
    let off = 0;
    while (off < buf.length) {
      off += writeSync(fd, buf, off, buf.length - off);
    }
  } finally {
    closeSync(fd);
  }
}

function parseCliArgs(argv) {
  const opts = {};
  for (let i = 0; i < argv.length; i += 2) {
    const k = argv[i];
    const v = argv[i + 1];
    if (!k || !k.startsWith('--') || v === undefined) {
      throw new Error(`invalid argument: ${k ?? ''}`);
    }
    opts[k.slice(2)] = v;
  }
  return opts;
}

function runCli(argv) {
  const [cmd, ...rest] = argv;
  if (cmd === 'check') {
    if (rest.length !== 0) {
      throw new Error('usage: check');
    }
    ensureSandboxAvailable();
    return;
  }
  if (cmd === 'run') {
    const opts = parseCliArgs(rest);
    const binPath = opts.binary;
    const expectedSha256 = opts['expected-sha256'];
    const inputPath = opts.input;
    const stdoutPath = opts.stdout;
    const stderrPath = opts.stderr;
    const timeoutS = Number(opts.timeout);
    if (!binPath || !expectedSha256 || !/^[0-9a-f]{64}$/.test(expectedSha256) || !inputPath || !stdoutPath || !stderrPath) {
      throw new Error('invalid run arguments');
    }
    if (!Number.isFinite(timeoutS) || timeoutS <= 0 || timeoutS > MAX_TIMEOUT_S) {
      throw new Error('invalid timeout');
    }
    const res = runSandboxedBinary({
      binPath,
      expectedSha256,
      inputPath,
      timeoutMs: Math.floor(timeoutS * 1000),
      maxBuffer: MAX_OUTPUT_BYTES,
      label: opts.label || path.basename(binPath),
    });
    writeExclusiveNoFollow(stdoutPath, res.stdout);
    writeExclusiveNoFollow(stderrPath, res.stderr);
    return;
  }
  throw new Error(`unknown command: ${cmd ?? ''}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    runCli(process.argv.slice(2));
  } catch (err) {
    process.stderr.write(`${err?.message || String(err)}\n`);
    process.exit(1);
  }
}
