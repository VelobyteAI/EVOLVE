import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const SCHEMA = 'evolve.ci.checkpoint.v1';
const FAMILIES = ['lookup', 'registry', 'authority', 'objective'];
const EVOLVE_SUBS = [['images', 'admitted_image'], ['receipts', 'admitted_receipt'], ['proofs', 'admitted_proof']];
const HEX64 = /^[0-9a-f]{64}$/;
const LIMITS = { manifest: 33554432, file: 33554432, files: 131072, lock: 4096, chunk: 65536 };
const ROLES = {
  family_executable: [0o500, /^(?:lookup|registry|authority|objective)\/evolve$/],
  family_proof_hashes: [0o600, /^(?:lookup|registry|authority|objective)\/proof-hashes\.txt$/],
  family_source_hashes: [0o600, /^(?:lookup|registry|authority|objective)\/source-hashes\.txt$/],
  registry_identity: [0o600, /^registry\/identity\.json$/],
  state: [0o600, /^\.evolve\/state\.json$/],
  lineage: [0o600, /^\.evolve\/lineage\.json$/],
  admitted_image: [0o500, /^\.evolve\/images\/([0-9a-f]{64})$/],
  admitted_receipt: [0o600, /^\.evolve\/receipts\/([0-9a-f]{64})$/],
  admitted_proof: [0o600, /^\.evolve\/proofs\/([0-9a-f]{64})$/],
};
const assert = (c, m) => { if (!c) throw new Error(m); };
const sha256Hex = (b) => createHash('sha256').update(b).digest('hex');
const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const hex64 = (v, l) => (assert(typeof v === 'string' && HEX64.test(v), `Invalid ${l}`), v);
const hexEq = (a, b) => HEX64.test(a) && HEX64.test(b) && timingSafeEqual(Buffer.from(a, 'hex'), Buffer.from(b, 'hex'));
const intMin = (v, min, l) => (assert(Number.isSafeInteger(v) && v >= min, `Invalid ${l}`), v);
const pathArg = (p, l) => (assert(typeof p === 'string' && p.length > 0 && !p.includes('\0'), `Invalid ${l}`), path.resolve(p));
const lstatOrNull = (p) => { try { return fs.lstatSync(p); } catch (e) { if (e?.code === 'ENOENT') return null; throw e; } };
const exactKeys = (o, ks, l) => assert(o && typeof o === 'object' && !Array.isArray(o) && JSON.stringify(Object.keys(o).sort(cmpAscii)) === JSON.stringify(ks), `Invalid ${l} schema`);

function checkDir(dirPath, label, create = false) {
  const st = lstatOrNull(dirPath);
  if (st === null && create) return fs.mkdirSync(dirPath, { mode: 0o700 });
  assert(st !== null && !st.isSymbolicLink() && st.isDirectory(), `Invalid ${label}: ${dirPath}`);
}
function writeAll(fd, buf, len = buf.length) {
  for (let off = 0; off < len;) {
    const n = fs.writeSync(fd, buf, off, len - off);
    assert(n > 0, 'Short write');
    off += n;
  }
}
function streamFd(fd, maxBytes, expectedSize, onChunk) {
  const chunk = Buffer.allocUnsafe(Math.min(LIMITS.chunk, Math.max(1, expectedSize ?? LIMITS.chunk)));
  const hash = createHash('sha256');
  let total = 0;
  for (;;) {
    const n = fs.readSync(fd, chunk, 0, chunk.length, null);
    if (n === 0) break;
    total += n;
    assert(total <= maxBytes && (expectedSize === null || total <= expectedSize), 'File exceeds size limit');
    hash.update(chunk.subarray(0, n));
    if (onChunk) onChunk(chunk, n);
  }
  return { sha256: hash.digest('hex'), size: total };
}
function openRegular(filePath, maxBytes, { requireExe = false, allowEmpty = false, exactSize = null, label = filePath } = {}) {
  const fd = fs.openSync(filePath, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const st = fs.fstatSync(fd);
    assert(st.isFile() && (allowEmpty || st.size > 0) && st.size <= maxBytes && (exactSize === null || st.size === exactSize), `Invalid regular file: ${label}`);
    if (requireExe) assert((st.mode & 0o100) !== 0, `Missing executable permission: ${label}`);
    return { fd, st };
  } catch (err) { fs.closeSync(fd); throw err; }
}
function scanRegular(filePath, maxBytes, opts = {}) {
  const { fd, st } = openRegular(filePath, maxBytes, opts);
  try {
    const res = streamFd(fd, maxBytes, st.size);
    assert(res.size === st.size, `Size mismatch reading ${opts.label ?? filePath}`);
    return res;
  } finally { fs.closeSync(fd); }
}
function readBounded(filePath, maxBytes, label = filePath) {
  const { fd, st } = openRegular(filePath, maxBytes, { label });
  try {
    const buf = fs.readFileSync(fd);
    assert(buf.length === st.size, `Size mismatch reading ${label}`);
    return { buf, sha256: sha256Hex(buf), size: buf.length };
  } finally { fs.closeSync(fd); }
}
function parseStateGeneration(buf) {
  const obj = JSON.parse(buf.toString('utf8'));
  assert(obj && typeof obj === 'object' && !Array.isArray(obj), 'Invalid .evolve/state.json schema');
  return intMin(obj.generation, 0, 'state.generation');
}
function writeNew(filePath, buf, mode) {
  const fd = fs.openSync(filePath, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | fs.constants.O_NOFOLLOW, mode);
  try { writeAll(fd, buf); fs.fsyncSync(fd); } finally { fs.closeSync(fd); }
}
function writeImmutable(dirPath, fileName, buf, mode) {
  const target = path.join(dirPath, fileName);
  if (lstatOrNull(target) !== null) return false;
  const tmpPath = path.join(dirPath, `.tmp-${randomBytes(8).toString('hex')}`);
  try { writeNew(tmpPath, buf, mode); fs.linkSync(tmpPath, target); return true; }
  finally { try { fs.unlinkSync(tmpPath); } catch {} }
}
function copyVerifiedObject(srcPath, dstPath, expectedSha256, expectedSize, mode, opts = {}) {
  const label = opts.label ?? srcPath;
  const { fd: srcFd } = openRegular(srcPath, LIMITS.file, { ...opts, exactSize: expectedSize, label });
  let dstFd = null, completed = false;
  try {
    dstFd = fs.openSync(dstPath, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | fs.constants.O_NOFOLLOW, mode);
    const res = streamFd(srcFd, LIMITS.file, expectedSize, (buf, n) => writeAll(dstFd, buf, n));
    assert(res.size === expectedSize && hexEq(res.sha256, expectedSha256), `Object mismatch for ${label}`);
    fs.fsyncSync(dstFd);
    completed = true;
  } finally {
    if (dstFd !== null) fs.closeSync(dstFd);
    fs.closeSync(srcFd);
    if (!completed) { try { fs.unlinkSync(dstPath); } catch {} }
  }
}
function checkCpDirs(cpRoot, create = false) {
  checkDir(cpRoot, 'checkpointDir', create);
  for (const n of fs.readdirSync(cpRoot).sort(cmpAscii)) assert(n === 'manifests' || n === 'objects', `Unexpected checkpoint entry: ${n}`);
  const manifestsDir = path.join(cpRoot, 'manifests'), objectsDir = path.join(cpRoot, 'objects');
  checkDir(manifestsDir, 'manifests directory', create);
  checkDir(objectsDir, 'objects directory', create);
  for (const n of fs.readdirSync(manifestsDir)) hex64(n, 'manifests entry');
  for (const n of fs.readdirSync(objectsDir)) hex64(n, 'objects entry');
  return { manifestsDir, objectsDir };
}

function parseManifest(rawBuf) {
  const m = JSON.parse(rawBuf.toString('utf8'));
  exactKeys(m, ['files', 'generation', 'pin', 'schema', 'source_sha256'], 'manifest');
  assert(m.schema === SCHEMA, 'Unexpected checkpoint manifest schema');
  intMin(m.pin, 1, 'manifest.pin');
  intMin(m.generation, 0, 'manifest.generation');
  hex64(m.source_sha256, 'manifest.source_sha256');
  assert(Array.isArray(m.files) && m.files.length >= FAMILIES.length * 2 && m.files.length <= LIMITS.files, 'Invalid manifest.files');
  const seen = new Set();
  const sizes = new Map();
  for (const item of m.files) {
    exactKeys(item, ['path', 'role', 'sha256', 'size'], 'manifest entry');
    hex64(item.sha256, `entry sha256 (${item.path})`);
    assert(Number.isSafeInteger(item.size) && item.size > 0 && item.size <= LIMITS.file, `Invalid size for ${item.path}`);
    if (sizes.has(item.sha256)) assert(sizes.get(item.sha256) === item.size, `Inconsistent object size for ${item.path}`);
    else sizes.set(item.sha256, item.size);
    const match = Object.hasOwn(ROLES, item.role) && typeof item.path === 'string' ? ROLES[item.role][1].exec(item.path) : null;
    assert(match && (!match[1] || match[1] === item.sha256) && !seen.has(item.path), `Unsafe or duplicate entry: ${item.path}`);
    seen.add(item.path);
  }
  for (const fam of FAMILIES) assert(seen.has(`${fam}/evolve`) && seen.has(`${fam}/proof-hashes.txt`), `Missing required files for ${fam}`);
  assert(seen.has('.evolve/state.json') || m.generation === 0, 'Missing .evolve/state.json for non-zero generation');
  return m;
}

function collectStoreFiles(storeDir) {
  checkDir(storeDir, 'store directory');
  for (const n of fs.readdirSync(storeDir).sort(cmpAscii)) assert(FAMILIES.includes(n) || n === '.evolve', `Unexpected store entry: ${n}`);
  const entries = [];
  let generation = 0;
  const addFile = (rel, role, required) => {
    const full = path.join(storeDir, rel);
    if (required || lstatOrNull(full) !== null) entries.push({ path: rel, role, ...scanRegular(full, LIMITS.file, { requireExe: ROLES[role][0] === 0o500, label: rel }) });
  };
  for (const fam of FAMILIES) {
    const famDir = path.join(storeDir, fam);
    checkDir(famDir, `${fam} directory`);
    const allowed = ['evolve', 'proof-hashes.txt', 'source-hashes.txt', 'build-commands.txt', ...(fam === 'registry' ? ['identity.json'] : [])];
    for (const n of fs.readdirSync(famDir).sort(cmpAscii)) assert(allowed.includes(n), `Unexpected ${fam} entry: ${n}`);
    for (const [fn, role, req] of [['evolve', 'family_executable', true], ['proof-hashes.txt', 'family_proof_hashes', true], ['source-hashes.txt', 'family_source_hashes', false]]) addFile(`${fam}/${fn}`, role, req);
    if (fam === 'registry') addFile('registry/identity.json', 'registry_identity', false);
  }
  const evolveDir = path.join(storeDir, '.evolve');
  if (lstatOrNull(evolveDir) !== null) {
    checkDir(evolveDir, '.evolve directory');
    for (const n of fs.readdirSync(evolveDir).sort(cmpAscii)) assert(['state.json', 'lineage.json', 'lock', 'images', 'receipts', 'proofs'].includes(n), `Unexpected .evolve entry: ${n}`);
    const statePath = path.join(evolveDir, 'state.json');
    if (lstatOrNull(statePath) !== null) {
      const stData = readBounded(statePath, LIMITS.file, '.evolve/state.json');
      generation = parseStateGeneration(stData.buf);
      entries.push({ path: '.evolve/state.json', role: 'state', sha256: stData.sha256, size: stData.size });
    }
    addFile('.evolve/lineage.json', 'lineage', false);
    if (lstatOrNull(path.join(evolveDir, 'lock')) !== null) scanRegular(path.join(evolveDir, 'lock'), LIMITS.lock, { allowEmpty: true, label: '.evolve/lock' });
    for (const [sub, role] of EVOLVE_SUBS) {
      const subDir = path.join(evolveDir, sub);
      if (lstatOrNull(subDir) === null) continue;
      checkDir(subDir, `.evolve/${sub}`);
      for (const name of fs.readdirSync(subDir).sort(cmpAscii)) {
        hex64(name, `.evolve/${sub} entry`);
        addFile(`.evolve/${sub}/${name}`, role, true);
        assert(hexEq(entries[entries.length - 1].sha256, name), `Content digest mismatch at .evolve/${sub}/${name}`);
      }
    }
  }
  entries.sort((a, b) => cmpAscii(a.path, b.path));
  assert(entries.length <= LIMITS.files, 'Store exceeds maximum checkpoint file count');
  return { files: entries, generation };
}

function freezeObject(srcPath, objectsDir, entry) {
  const objPath = path.join(objectsDir, entry.sha256);
  if (lstatOrNull(objPath) !== null) {
    const existing = scanRegular(objPath, LIMITS.file, { label: `objects/${entry.sha256}` });
    return assert(existing.size === entry.size && hexEq(existing.sha256, entry.sha256), `Object mismatch for ${entry.path}`);
  }
  const tmpPath = path.join(objectsDir, `.tmp-${randomBytes(8).toString('hex')}`);
  try { copyVerifiedObject(srcPath, tmpPath, entry.sha256, entry.size, 0o600, { requireExe: ROLES[entry.role][0] === 0o500, label: entry.path }); fs.linkSync(tmpPath, objPath); }
  finally { try { fs.unlinkSync(tmpPath); } catch {} }
}

export function freezeCheckpoint(storeDir, checkpointDir, { sourceDigest, pin, minGeneration = 0 } = {}) {
  const srcRoot = pathArg(storeDir, 'storeDir'), cpRoot = pathArg(checkpointDir, 'checkpointDir');
  hex64(sourceDigest, 'sourceDigest'); intMin(pin, 1, 'pin'); intMin(minGeneration, 0, 'minGeneration');
  checkDir(path.dirname(cpRoot), 'checkpoint parent directory');
  const { files, generation } = collectStoreFiles(srcRoot);
  assert(generation >= minGeneration, `Store generation rollback refused (${generation} < ${minGeneration})`);
  const manifestBuf = Buffer.from(`${JSON.stringify({ schema: SCHEMA, pin, generation, source_sha256: sourceDigest, files: files.map(({ path: p, role, sha256, size }) => ({ path: p, role, sha256, size })) })}\n`, 'utf8');
  assert(manifestBuf.length <= LIMITS.manifest, 'Manifest exceeds maximum byte limit');
  const manifestSha256 = sha256Hex(manifestBuf), { manifestsDir, objectsDir } = checkCpDirs(cpRoot, true);
  let manifestExists = false;
  for (const name of fs.readdirSync(manifestsDir).sort(cmpAscii)) {
    const existing = readBounded(path.join(manifestsDir, name), LIMITS.manifest, `manifests/${name}`);
    assert(hexEq(existing.sha256, name), `Manifest digest mismatch: manifests/${name}`);
    const parsed = parseManifest(existing.buf);
    assert(pin >= parsed.pin, `Checkpoint pin rollback refused (${pin} < ${parsed.pin})`);
    assert(pin > parsed.pin || hexEq(name, manifestSha256), 'Checkpoint pin reuse with modified manifest refused');
    if (hexEq(name, manifestSha256)) manifestExists = true;
  }
  const written = new Set();
  let totalBytes = 0;
  for (const f of files) {
    totalBytes += f.size;
    if (!written.has(f.sha256)) { freezeObject(path.join(srcRoot, f.path), objectsDir, f); written.add(f.sha256); }
  }
  if (!manifestExists) assert(writeImmutable(manifestsDir, manifestSha256, manifestBuf, 0o600), `Manifest already exists: ${manifestSha256}`);
  return { schema: SCHEMA, pin, generation, sourceDigest, manifestSha256, fileCount: files.length, totalBytes };
}

export function restoreCheckpoint(checkpointDir, destDir, { sourceDigest, manifestSha256, minPin = 1, minGeneration = 0 } = {}) {
  const cpRoot = pathArg(checkpointDir, 'checkpointDir'), destRoot = pathArg(destDir, 'destDir');
  assert(destRoot !== '/' && lstatOrNull(destRoot) === null, `Destination exists or invalid: ${destRoot}`);
  hex64(sourceDigest, 'sourceDigest'); hex64(manifestSha256, 'manifestSha256'); intMin(minPin, 1, 'minPin'); intMin(minGeneration, 0, 'minGeneration');
  const parentDir = path.dirname(destRoot);
  checkDir(parentDir, 'destination parent directory');
  const { manifestsDir, objectsDir } = checkCpDirs(cpRoot);
  const manifestData = readBounded(path.join(manifestsDir, manifestSha256), LIMITS.manifest, `manifests/${manifestSha256}`);
  assert(hexEq(manifestData.sha256, manifestSha256), 'Independent checkpoint manifest pin mismatch');
  const manifest = parseManifest(manifestData.buf);
  assert(manifest.pin >= minPin, `Checkpoint pin rollback refused (${manifest.pin} < ${minPin})`);
  assert(manifest.generation >= minGeneration, `Checkpoint generation rollback refused (${manifest.generation} < ${minGeneration})`);
  assert(hexEq(manifest.source_sha256, sourceDigest), 'Protected source identity mismatch');
  const stageDir = fs.mkdtempSync(path.join(parentDir, '.evolve-restore-'));
  let renamed = false, totalBytes = 0;
  try {
    fs.chmodSync(stageDir, 0o700);
    for (const fam of FAMILIES) fs.mkdirSync(path.join(stageDir, fam), { mode: 0o700 });
    if (manifest.files.some((f) => f.path.startsWith('.evolve/'))) {
      for (const dir of ['.evolve', ...EVOLVE_SUBS.map(([s]) => `.evolve/${s}`)]) {
        if (dir === '.evolve' || manifest.files.some((f) => f.path.startsWith(`${dir}/`))) fs.mkdirSync(path.join(stageDir, dir), { mode: 0o700 });
      }
      writeNew(path.join(stageDir, '.evolve', 'lock'), Buffer.alloc(0), 0o600);
    }
    for (const entry of manifest.files) {
      totalBytes += entry.size;
      copyVerifiedObject(path.join(objectsDir, entry.sha256), path.join(stageDir, entry.path), entry.sha256, entry.size, ROLES[entry.role][0], { label: entry.path });
    }
    const statePath = path.join(stageDir, '.evolve', 'state.json');
    if (lstatOrNull(statePath) !== null) assert(parseStateGeneration(readBounded(statePath, LIMITS.file, '.evolve/state.json').buf) === manifest.generation, 'Restored state generation mismatch');
    else assert(manifest.generation === 0, 'Missing .evolve/state.json for non-zero generation');
    assert(lstatOrNull(destRoot) === null, `Destination already exists: ${destRoot}`);
    fs.renameSync(stageDir, destRoot);
    renamed = true;
  } finally { if (!renamed) fs.rmSync(stageDir, { recursive: true, force: true }); }
  return { schema: SCHEMA, pin: manifest.pin, generation: manifest.generation, sourceDigest, manifestSha256, fileCount: manifest.files.length, totalBytes, destDir: destRoot };
}
