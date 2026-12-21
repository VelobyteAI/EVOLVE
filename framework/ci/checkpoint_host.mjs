import { createHash, timingSafeEqual } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { freezeCheckpoint, restoreCheckpoint } from './checkpoint.mjs';

const MAX_FILE = 33554432;
const FAMILIES = ['lookup', 'registry', 'authority', 'objective'];
const EVOLVE_ALLOWED = new Set(['state.json', 'lineage.json', 'lock', 'images', 'receipts', 'proofs']);
const HEX64 = /^[0-9a-f]{64}$/;
const OID_RE = /^[0-9a-f]{40}([0-9a-f]{24})?$/;
const VERDICT_LINE_RE = /^([0-9a-f]{64})  (?:bazel-out\/k8-fastbuild\/bin\/)?entry\/entry\.verdict$/;
const STRIP_ENV = ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_COMMON_DIR', 'GIT_GRAFT_FILE', 'GIT_REPLACE_REFS', 'GIT_NO_REPLACE_OBJECTS', 'GIT_SHALLOW_FILE', 'GIT_NAMESPACE', 'GIT_EXTERNAL_DIFF', 'GIT_CONFIG', 'GIT_CONFIG_PARAMETERS', 'GIT_CONFIG_COUNT', 'GIT_TEMPLATE_DIR'];
const assert = (c, m) => { if (!c) throw new Error(m); };
const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const sha256 = (b) => createHash('sha256').update(b).digest('hex');
const hexEq = (a, b) => typeof a === 'string' && typeof b === 'string' && HEX64.test(a) && HEX64.test(b) && timingSafeEqual(Buffer.from(a, 'hex'), Buffer.from(b, 'hex'));
const validOid = (s) => typeof s === 'string' && OID_RE.test(s);
const lstatOrNull = (p) => { try { return fs.lstatSync(p); } catch (e) { if (e?.code === 'ENOENT') return null; throw e; } };
const isSameOrWithin = (child, parent) => child === parent || child.startsWith(parent === '/' ? '/' : `${parent}/`);

function remMs() {
  const raw = process.env.EVOLVE_DEADLINE;
  const r = raw === undefined ? 600000 : (assert(raw.trim().length > 0, 'deadline exceeded'), Number(raw) * 1000 - Date.now());
  assert(Number.isFinite(r) && r > 0, 'deadline exceeded');
  return Math.min(r, 600000);
}

function cleanEnv() {
  const env = { ...process.env };
  for (const k of STRIP_ENV) delete env[k];
  return env;
}

function checkPrivate(p, isDir, mask = 0o077, exe = false) {
  const st = fs.lstatSync(p);
  assert(!st.isSymbolicLink() && (isDir ? st.isDirectory() : st.isFile()) && st.uid === process.geteuid() && (st.mode & mask) === 0 && (!exe || (st.mode & 0o100) !== 0), `invalid path: ${p}`);
  return st;
}

function readStream(p, maxBytes, allowEmpty, onChunk) {
  const fd = fs.openSync(p, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const st = fs.fstatSync(fd);
    assert(st.isFile() && (allowEmpty || st.size > 0) && (maxBytes === null || st.size <= maxBytes), `invalid file: ${p}`);
    const chunk = Buffer.allocUnsafe(Math.min(65536, Math.max(1, st.size)));
    let total = 0;
    for (;;) {
      const n = fs.readSync(fd, chunk, 0, chunk.length, null);
      if (n === 0) break;
      total += n;
      assert((maxBytes === null || total <= maxBytes) && total <= st.size, `file exceeds size limit: ${p}`);
      onChunk(chunk.subarray(0, n));
    }
    assert(total === st.size, `size mismatch reading ${p}`);
    return total;
  } finally { fs.closeSync(fd); }
}

function streamHash(p, maxBytes = MAX_FILE, allowEmpty = false) {
  const h = createHash('sha256');
  const size = readStream(p, maxBytes, allowEmpty, (c) => h.update(c));
  return { sha256: h.digest('hex'), size };
}

function readBounded(p, maxBytes = MAX_FILE) {
  const parts = [];
  const h = createHash('sha256');
  const size = readStream(p, maxBytes, true, (c) => { const b = Buffer.from(c); parts.push(b); h.update(b); });
  return { buf: Buffer.concat(parts), sha256: h.digest('hex'), size };
}

function resolveTarget(p, label) {
  assert(typeof p === 'string' && p.length > 0 && !p.includes('\0'), `invalid ${label}`);
  const abs = path.resolve(p), st = lstatOrNull(abs);
  if (st !== null) {
    assert(!st.isSymbolicLink(), `${label} must not be symlink`);
    return fs.realpathSync(abs);
  }
  const parent = path.dirname(abs), pst = lstatOrNull(parent);
  assert(pst !== null && !pst.isSymbolicLink() && pst.isDirectory(), `invalid ${label} parent directory`);
  return path.join(fs.realpathSync(parent), path.basename(abs));
}

function checkOutside(real, repoRoot, label) {
  assert(!isSameOrWithin(real, repoRoot), `${label} must be outside repository`);
  assert(!isSameOrWithin(repoRoot, real), `${label} must not contain repository`);
}

function checkNonOverlapping(a, b, labelA, labelB) {
  assert(!isSameOrWithin(a, b) && !isSameOrWithin(b, a), `${labelA} and ${labelB} must not overlap`);
}

function inspectCheckout(repoRoot) {
  checkPrivate(repoRoot, true, 0o022);
  const gitDot = lstatOrNull(path.join(repoRoot, '.git'));
  assert(!gitDot || !gitDot.isSymbolicLink(), 'invalid git');
  const env = cleanEnv();
  const gitEnv = { ...env, GIT_TERMINAL_PROMPT: '0', GIT_ASKPASS: '/bin/false', GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1', GIT_NO_REPLACE_OBJECTS: '1' };
  const git = (...a) => execFileSync('git', ['-C', repoRoot, '-c', `safe.directory=${repoRoot}`, '-c', 'core.autocrlf=false', '-c', 'core.symlinks=false', '-c', 'core.quotePath=false', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null', '-c', 'core.filemode=true', ...a], { env: gitEnv, encoding: 'utf8', timeout: remMs(), maxBuffer: 16 * 1024 * 1024 });
  assert(git('rev-parse', '--show-toplevel').trim() === repoRoot, 'git repository required');
  const gst = lstatOrNull(path.resolve(repoRoot, git('rev-parse', '--git-path', 'info/grafts').trim()));
  assert(gst === null || (!gst.isSymbolicLink() && gst.isFile() && gst.size === 0), 'git grafts present');
  assert(git('rev-parse', '--is-shallow-repository').trim() === 'false', 'shallow history');
  assert(git('status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignored=matching') === '', 'unclean source');
  const coCommit = git('rev-parse', '--verify', '--quiet', '--end-of-options', 'HEAD^{commit}').trim();
  assert(validOid(coCommit), 'invalid HEAD commit');
  const coTree = git('rev-parse', '--verify', '--quiet', '--end-of-options', `${coCommit}^{tree}`).trim();
  assert(validOid(coTree), 'invalid HEAD tree');
  const raw = git('ls-tree', '-z', '--', coTree, 'library/implementations');
  if (!raw) {
    assert(lstatOrNull(path.join(repoRoot, 'library/implementations')) === null, 'untracked implementations');
    return { coCommit, coTree, implTree: '' };
  }
  const implEntries = raw.split('\0').filter(Boolean);
  assert(implEntries.length === 1 && implEntries[0].endsWith('\tlibrary/implementations'), 'invalid implementations tree entry');
  const [implMode, implType, implTree] = implEntries[0].split('\t')[0].split(' ');
  assert(implMode === '040000' && implType === 'tree' && validOid(implTree), 'invalid implementations tree');
  const implDir = lstatOrNull(path.join(repoRoot, 'library/implementations'));
  assert(implDir && !implDir.isSymbolicLink() && implDir.isDirectory(), 'missing implementations directory');
  return { coCommit, coTree, implTree };
}

function scanCheckout(repoRoot, co) {
  const lines = [];
  const walk = (dir, prefix) => {
    for (const ent of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => cmpAscii(a.name, b.name))) {
      if (!prefix && ent.name === '.git') continue;
      const rel = prefix ? `${prefix}/${ent.name}` : ent.name, full = path.join(dir, ent.name);
      const st = fs.lstatSync(full);
      assert(!st.isSymbolicLink(), `disallowed symlink: ${rel}`);
      if (st.isDirectory()) {
        const before = lines.length;
        walk(full, rel);
        if (rel.startsWith('library/implementations/')) assert(lines.length > before, `empty directory: ${rel}`);
      } else {
        assert(st.isFile(), `disallowed entry: ${rel}`);
        lines.push(`${(st.mode & 0o100) !== 0 ? '1' : '0'} ${streamHash(full, null, true).sha256}  ${rel}\n`);
      }
    }
  };
  walk(repoRoot, '');
  const h = createHash('sha256');
  h.update('evolve.checkout.tree.v1\n');
  for (const line of lines.sort(cmpAscii)) h.update(line);
  const treeDigest = h.digest('hex');
  return sha256(Buffer.from(`evolve.checkpoint.source.v3\ntree ${treeDigest}\ncommit ${co.coCommit}\nco_tree ${co.coTree}\nimpl_tree ${co.implTree}\n`, 'utf8'));
}

function verifySameCheckout(repoRoot, co, sourceDigest) {
  remMs();
  const cur = inspectCheckout(repoRoot);
  assert(cur.coCommit === co.coCommit && cur.coTree === co.coTree && cur.implTree === co.implTree && hexEq(scanCheckout(repoRoot, cur), sourceDigest), 'checkout changed');
  remMs();
}

function verifyStore(storeDir, repoRoot, co) {
  checkPrivate(storeDir, true, 0o022);
  const storeFiles = new Map();
  for (const n of fs.readdirSync(storeDir)) assert(FAMILIES.includes(n) || n === '.evolve', `unexpected store entry: ${n}`);
  for (const fam of FAMILIES) {
    const famDir = path.join(storeDir, fam);
    checkPrivate(famDir, true, 0o077);
    const allowed = ['evolve', 'proof-hashes.txt', 'source-hashes.txt', 'build-commands.txt', ...(fam === 'registry' ? ['identity.json'] : [])];
    for (const n of fs.readdirSync(famDir)) assert(allowed.includes(n), `unexpected ${fam} entry: ${n}`);
    const shPath = path.join(famDir, 'source-hashes.txt');
    checkPrivate(shPath, false, 0o022);
    storeFiles.set(`${fam}/source-hashes.txt`, streamHash(shPath, MAX_FILE, false));
    const phPath = path.join(famDir, 'proof-hashes.txt');
    checkPrivate(phPath, false, 0o022);
    const ph = readBounded(phPath, MAX_FILE);
    storeFiles.set(`${fam}/proof-hashes.txt`, { sha256: ph.sha256, size: ph.size });
    const bcPath = path.join(famDir, 'build-commands.txt');
    if (lstatOrNull(bcPath) !== null) checkPrivate(bcPath, false, 0o022);
    const exePath = path.join(famDir, 'evolve');
    checkPrivate(exePath, false, 0o022, true);
    const exe = streamHash(exePath, MAX_FILE, false);
    storeFiles.set(`${fam}/evolve`, exe);
    const vLines = ph.buf.toString('utf8').trimEnd().split('\n').filter((l) => VERDICT_LINE_RE.test(l));
    assert(vLines.length === 1 && hexEq(exe.sha256, vLines[0].slice(0, 64)), `verdict mismatch in ${fam}`);
  }
  const idPath = path.join(storeDir, 'registry', 'identity.json');
  checkPrivate(idPath, false, 0o022);
  const idData = readBounded(idPath, MAX_FILE);
  storeFiles.set('registry/identity.json', { sha256: idData.sha256, size: idData.size });
  const idObj = JSON.parse(idData.buf.toString('utf8'));
  assert(idObj && typeof idObj === 'object' && !Array.isArray(idObj) && idObj.schema === 'evolve.caller.identity.v1' && HEX64.test(idObj.law), 'invalid registry identity');
  const evolveDir = path.join(storeDir, '.evolve');
  let generation = 0, entries = [], snapshot = '';
  if (!co.implTree) {
    assert(lstatOrNull(evolveDir) === null, 'stale store state');
  } else {
    checkPrivate(evolveDir, true);
    for (const n of fs.readdirSync(evolveDir)) assert(EVOLVE_ALLOWED.has(n), `unexpected .evolve entry: ${n}`);
    const lockPath = path.join(evolveDir, 'lock');
    if (lstatOrNull(lockPath) !== null) checkPrivate(lockPath, false);
    const statePath = path.join(evolveDir, 'state.json'), linPath = path.join(evolveDir, 'lineage.json');
    checkPrivate(statePath, false);
    checkPrivate(linPath, false);
    const stData = readBounded(statePath, MAX_FILE), linData = readBounded(linPath, MAX_FILE);
    storeFiles.set('.evolve/state.json', { sha256: stData.sha256, size: stData.size });
    storeFiles.set('.evolve/lineage.json', { sha256: linData.sha256, size: linData.size });
    const state = JSON.parse(stData.buf.toString('utf8')), lin = JSON.parse(linData.buf.toString('utf8'));
    assert(lin && typeof lin === 'object' && !Array.isArray(lin) && lin.schema === 'evolve.local.replay.lineage.v1', 'invalid lineage schema');
    assert(lin.checkout_commit === co.coCommit && lin.checkout_tree === co.coTree && lin.implementations_tree === co.implTree, 'lineage checkout mismatch');
    assert(validOid(lin.framework_base_commit) && validOid(lin.framework_base_tree) && validOid(lin.final_replay_commit) && validOid(lin.final_replay_tree), 'invalid lineage replay oids');
    assert(lin.final_replay_tree === co.coTree && lin.framework_base_tree !== lin.final_replay_tree, 'lineage final replay tree mismatch');
    assert(state && typeof state === 'object' && !Array.isArray(state) && Number.isSafeInteger(state.generation) && state.generation > 0, 'invalid state');
    assert(Array.isArray(state.entries) && state.entries.length === state.generation && state.records && typeof state.records === 'object' && !Array.isArray(state.records) && Object.keys(state.records).length === state.generation, 'stale state');
    assert(Array.isArray(lin.admissions) && lin.admissions.length === state.generation, 'stale lineage');
    const seenKeys = new Set(), seenMembers = new Set();
    for (let i = 0; i < state.generation; i += 1) {
      const adm = lin.admissions[i], e = state.entries[state.generation - 1 - i], rec = typeof adm?.member === 'string' && Object.hasOwn(state.records, adm.member) ? state.records[adm.member] : null;
      assert(adm && typeof adm === 'object' && adm.generation === i + 1 && typeof adm.key === 'string' && adm.key.length > 0 && !seenKeys.has(adm.key) && !seenMembers.has(adm.member), `lineage order mismatch at ${i}`);
      seenKeys.add(adm.key);
      seenMembers.add(adm.member);
      assert(validOid(adm.source_commit) && validOid(adm.source_parent) && validOid(adm.source_tree) && validOid(adm.package_tree), `invalid source oids: ${adm.key}`);
      assert(validOid(adm.replay_base) && validOid(adm.replay_head) && validOid(adm.replay_base_tree) && validOid(adm.replay_head_tree) && adm.replay_base !== adm.replay_head && adm.replay_base_tree !== adm.replay_head_tree, `invalid replay oids: ${adm.key}`);
      const expBase = i === 0 ? lin.framework_base_commit : lin.admissions[i - 1].replay_head;
      const expBaseTree = i === 0 ? lin.framework_base_tree : lin.admissions[i - 1].replay_head_tree;
      assert(adm.replay_base === expBase && adm.replay_base_tree === expBaseTree, `replay continuity mismatch: ${adm.key}`);
      if (i === state.generation - 1) assert(adm.replay_head === lin.final_replay_commit && adm.replay_head_tree === lin.final_replay_tree, 'final replay mismatch');
      assert(Array.isArray(e) && e.length === 5 && e.every((x) => typeof x === 'string' && HEX64.test(x)) && adm.member === e[0] && adm.law === e[1] && adm.artifact === e[3], `entry mismatch: ${adm.key}`);
      assert(rec && typeof rec === 'object' && hexEq(rec.receipt_sha256, adm.receipt_sha256) && HEX64.test(rec.proof_manifest_sha256) && HEX64.test(rec.prior_snapshot) && HEX64.test(adm.snapshot), `record mismatch: ${adm.key}`);
      if (i > 0) assert(hexEq(rec.prior_snapshot, lin.admissions[i - 1].snapshot), `snapshot continuity mismatch: ${adm.key}`);
      const rcpPath = path.join(evolveDir, 'receipts', rec.receipt_sha256);
      checkPrivate(rcpPath, false);
      const rcp = JSON.parse(readBounded(rcpPath, MAX_FILE).buf.toString('utf8'));
      assert(rcp && typeof rcp === 'object' && rcp.base === adm.replay_base && rcp.head === adm.replay_head && rcp.base_tree === adm.replay_base_tree && rcp.tree === adm.replay_head_tree && rcp.key === adm.key, `receipt continuity mismatch: ${adm.key}`);
    }
    const recs = Object.values(state.records);
    for (const [sub, vals, exe] of [['images', state.entries.map((e) => e[3]), true], ['receipts', recs.map((r) => r.receipt_sha256), false], ['proofs', recs.map((r) => r.proof_manifest_sha256), false]]) {
      const subDir = path.join(evolveDir, sub);
      checkPrivate(subDir, true);
      const want = new Set(vals), actual = fs.readdirSync(subDir);
      assert(actual.length === want.size && actual.every((n) => want.has(n)), `object mismatch in .evolve/${sub}`);
      for (const n of actual) {
        const p = path.join(subDir, n);
        checkPrivate(p, false, 0o077, exe);
        const obj = streamHash(p, MAX_FILE, false);
        assert(hexEq(obj.sha256, n), `digest mismatch in .evolve/${sub}/${n}`);
        storeFiles.set(`.evolve/${sub}/${n}`, obj);
      }
    }
    generation = state.generation;
    entries = state.entries;
    snapshot = lin.admissions[generation - 1].snapshot;
  }
  const env = cleanEnv();
  const evolveExe = path.join(repoRoot, 'evolve');
  checkPrivate(evolveExe, false, 0o022, true);
  for (const law of new Set([idObj.law, ...entries.map((e) => e[1])])) {
    const q = JSON.parse(execFileSync(evolveExe, ['query', storeDir, law], { env, encoding: 'utf8', timeout: remMs(), maxBuffer: 16 * 1024 * 1024 }));
    const want = entries.filter((e) => e[1] === law);
    assert(q.law === law && q.generation === generation && HEX64.test(q.snapshot) && (generation === 0 || hexEq(q.snapshot, snapshot)), 'query snapshot mismatch');
    assert(Array.isArray(q.items) && q.items.length === want.length && q.items.every((it, i) => it.available === false && it.member === want[i][0] && it.law === want[i][1] && it.proof === want[i][2] && it.artifact === want[i][3] && it.requires_key === want[i][4]), 'query mismatch');
  }
  return { generation, storeFiles };
}

function sameInventory(m, storeGen, sourceDigest, storeFiles) {
  if (!m || m.generation !== storeGen || !hexEq(m.source_sha256, sourceDigest)) return false;
  if (!Array.isArray(m.files) || m.files.length !== storeFiles.size) return false;
  const seen = new Set();
  for (const f of m.files) {
    if (typeof f?.path !== 'string' || seen.has(f.path)) return false;
    seen.add(f.path);
    const cur = storeFiles.get(f.path);
    if (!cur || f.size !== cur.size || !hexEq(f.sha256, cur.sha256)) return false;
  }
  return true;
}

function freezeOpts(cacheDir, storeGen, sourceDigest, storeFiles) {
  const mDir = path.join(cacheDir, 'manifests');
  if (lstatOrNull(mDir) === null) return { sourceDigest, pin: 1, minGeneration: storeGen };
  checkPrivate(mDir, true);
  let maxPin = 0, maxGen = 0, maxManifest = null;
  for (const n of fs.readdirSync(mDir)) {
    const p = path.join(mDir, n);
    checkPrivate(p, false);
    const m = JSON.parse(readBounded(p, MAX_FILE).buf.toString('utf8'));
    if (m.pin > maxPin) { maxPin = m.pin; maxManifest = m; }
    if (m.generation > maxGen) maxGen = m.generation;
  }
  const pin = maxPin > 0 && sameInventory(maxManifest, storeGen, sourceDigest, storeFiles) ? maxPin : maxPin + 1;
  return { sourceDigest, pin, minGeneration: maxGen };
}

const args = process.argv.slice(2);
const [cmd, a1, a2, a3] = args;
const repoRoot = fs.realpathSync(path.resolve(import.meta.dirname, '../..'));
let stageRoot = null;
try {
  remMs();
  const co = inspectCheckout(repoRoot), sourceDigest = scanCheckout(repoRoot, co);
  if (cmd === 'freeze') {
    assert(args.length === 3, 'usage: freeze STORE CACHE');
    const storeReal = resolveTarget(a1, 'STORE'), cacheReal = resolveTarget(a2, 'CACHE');
    checkOutside(storeReal, repoRoot, 'STORE');
    checkOutside(cacheReal, repoRoot, 'CACHE');
    checkNonOverlapping(storeReal, cacheReal, 'STORE', 'CACHE');
    if (lstatOrNull(cacheReal) !== null) {
      checkPrivate(cacheReal, true);
      for (const sub of ['manifests', 'objects']) {
        const sp = path.join(cacheReal, sub);
        if (lstatOrNull(sp) !== null) checkPrivate(sp, true);
      }
    }
    const { generation, storeFiles } = verifyStore(storeReal, repoRoot, co);
    if (lstatOrNull(path.join(cacheReal, 'objects')) !== null) {
      for (const { sha256: objSha } of storeFiles.values()) {
        const op = path.join(cacheReal, 'objects', objSha);
        if (lstatOrNull(op) !== null) checkPrivate(op, false);
      }
    }
    verifySameCheckout(repoRoot, co, sourceDigest);
    process.stdout.write(`${freezeCheckpoint(storeReal, cacheReal, freezeOpts(cacheReal, generation, sourceDigest, storeFiles)).manifestSha256}\n`);
  } else if (cmd === 'restore') {
    assert(args.length === 4, 'usage: restore CACHE DIGEST OUT');
    assert(typeof a2 === 'string' && HEX64.test(a2), 'invalid DIGEST');
    const cacheReal = resolveTarget(a1, 'CACHE'), outReal = resolveTarget(a3, 'OUT');
    assert(outReal !== '/' && lstatOrNull(outReal) === null, 'invalid OUT');
    checkOutside(cacheReal, repoRoot, 'CACHE');
    checkOutside(outReal, repoRoot, 'OUT');
    checkNonOverlapping(cacheReal, outReal, 'CACHE', 'OUT');
    for (const [p, isDir] of [[cacheReal, true], [path.join(cacheReal, 'manifests'), true], [path.join(cacheReal, 'objects'), true], [path.join(cacheReal, 'manifests', a2), false]]) checkPrivate(p, isDir);
    const mData = readBounded(path.join(cacheReal, 'manifests', a2), MAX_FILE);
    assert(hexEq(mData.sha256, a2), 'manifest digest mismatch');
    const mObj = JSON.parse(mData.buf.toString('utf8'));
    if (Array.isArray(mObj?.files)) {
      for (const f of mObj.files) {
        if (typeof f?.sha256 === 'string' && HEX64.test(f.sha256)) checkPrivate(path.join(cacheReal, 'objects', f.sha256), false);
      }
    }
    const parent = path.dirname(outReal);
    stageRoot = fs.mkdtempSync(path.join(parent, '.evolve-restore-'));
    fs.chmodSync(stageRoot, 0o700);
    const stageOut = path.join(stageRoot, 'out');
    restoreCheckpoint(cacheReal, stageOut, { sourceDigest, manifestSha256: a2, minPin: 1, minGeneration: 0 });
    verifyStore(stageOut, repoRoot, co);
    verifySameCheckout(repoRoot, co, sourceDigest);
    const parentSt = lstatOrNull(parent);
    assert(parentSt !== null && !parentSt.isSymbolicLink() && parentSt.isDirectory(), 'invalid OUT parent directory');
    assert(lstatOrNull(outReal) === null, 'OUT already exists');
    fs.renameSync(stageOut, outReal);
  } else throw new Error(`unknown command: ${cmd ?? ''}`);
} finally { if (stageRoot) fs.rmSync(stageRoot, { recursive: true, force: true }); }
