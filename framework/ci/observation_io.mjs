import { createHash } from 'node:crypto';
import { lstatSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const fail = (msg) => { process.stderr.write(`${msg}\n`); process.exit(1); };
const sha256 = (buf) => createHash('sha256').update(buf).digest('hex');
const cmpAscii = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

function parseArgs(argv) {
  const opts = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!argv[i]?.startsWith('--') || argv[i + 1] === undefined) fail(`invalid argument: ${argv[i] ?? ''}`);
    opts[argv[i].slice(2)] = argv[i + 1];
  }
  return opts;
}

const readJsonWithHash = (p) => { const b = readFileSync(p); return { data: JSON.parse(b.toString('utf8')), sha256: sha256(b), bytes: b.length }; };

function parseStages(filePath, finishedMs) {
  const out = {};
  for (const line of readFileSync(filePath, 'utf8').trim().split('\n')) {
    if (!line) continue;
    const [name, s, f] = line.split('\t');
    out[name] = { started_ms: Number(s), finished_ms: f === '0' ? finishedMs : Number(f) };
  }
  return out;
}

function hashTree(rootDir, { prefix = '', skipRel = '' } = {}) {
  const entries = [];
  const walk = (absDir, relDir) => {
    for (const name of readdirSync(absDir).sort(cmpAscii)) {
      const rel = relDir ? `${relDir}/${name}` : name;
      if (skipRel && rel === skipRel) continue;
      const st = lstatSync(path.join(absDir, name));
      if (st.isSymbolicLink()) fail(`disallowed symlink: ${rel}`);
      if (st.isDirectory()) walk(path.join(absDir, name), rel);
      else if (st.isFile()) entries.push([prefix ? `${prefix}/${rel}` : rel, sha256(readFileSync(path.join(absDir, name)))]);
      else fail(`disallowed file type: ${rel}`);
    }
  };
  walk(rootDir, '');
  entries.sort((a, b) => cmpAscii(a[0], b[0]));
  return { sha256: sha256(Buffer.from(entries.map(([k, v]) => `${v}  ${k}\n`).join(''), 'utf8')), file_count: entries.length, files: Object.fromEntries(entries) };
}

function emitSubject(opts) {
  const wl = JSON.parse(readFileSync(opts['wl-file'], 'utf8')), policy = JSON.parse(readFileSync(opts['policy-file'], 'utf8'));
  const subject = {
    schema: 'evolve.ci.subject.v1', emitted_ms: Date.now(), base: opts.base, head: opts.head, base_tree: opts['base-tree'], head_tree: opts['head-tree'],
    key: opts.key, mode: opts.mode, deadline_epoch: Number(opts.deadline), workload: wl, policy: { sha256: wl.policy_sha256, limits: policy.limits },
    sdk: { release_sha256: opts['sdk-release-sha'], rattle_compiler_sha256: opts['rattle-compiler-sha'], rattle_source_sha256: opts['rattle-source-sha'] },
    recipe: { baseline_build: 'framework/entry/build.sh', candidate_build: 'framework/entry/build.sh', bench: 'framework/bench/run_paired.sh', authorize: 'framework/ci/authorize.sh', caller: wl.caller, generator: wl.generator, objective_caller: wl.objective_caller },
    submitted: { ...hashTree(opts['cand-dir'], { prefix: `library/implementations/${opts.key}` }), manifest_sha256: wl.manifest_sha256 },
    protected_closure: hashTree(opts['src-before'], { skipRel: 'library/implementations' }),
  };
  writeFileSync(opts.out, `${JSON.stringify(subject, null, 2)}\n`, { encoding: 'utf8', mode: 0o644, flag: 'wx' });
}

function writeObservation(opts) {
  const sub = readJsonWithHash(opts.subject), meas = readJsonWithHash(opts.measurement), rcp = readJsonWithHash(opts.receipt);
  const benchObs = JSON.parse(readFileSync(opts['bench-obs'], 'utf8')), authMeta = JSON.parse(readFileSync(opts['auth-meta'], 'utf8'));
  const finishedMs = Date.now(), gateStages = parseStages(opts['gate-stages'], finishedMs), authStages = parseStages(opts['auth-stages'], finishedMs);
  const observation = {
    schema: 'evolve.ci.observation.v1', base: sub.data.base, head: sub.data.head, base_tree: sub.data.base_tree, head_tree: sub.data.head_tree,
    key: sub.data.key, mode: sub.data.mode, workload: sub.data.workload.workload,
    subject: { schema: sub.data.schema, sha256: sub.sha256, bytes: sub.bytes, path: 'subject.json' },
    submitted: sub.data.submitted, protected_closure: sub.data.protected_closure, sdk: sub.data.sdk,
    measurement: { schema: meas.data.schema, sha256: meas.sha256, bytes: meas.bytes, path: 'measurement.json' },
    receipt: { schema: rcp.data.schema, sha256: rcp.sha256, bytes: rcp.bytes, path: 'receipt.json' },
    environment: { os: os.type(), kernel_release: os.release(), arch: os.machine(), cpus: os.availableParallelism(), total_mem_bytes: os.totalmem(), node_version: process.version, child_env: 'empty' },
    stages: { ...gateStages, ...benchObs.stages, ...authStages }, runs: benchObs.runs, equivalence: authMeta.equivalence,
    objective: { caller: sub.data.workload.objective_caller, ...authMeta.objective, build: authStages.objective_build, check: authStages.objective_check },
  };
  writeFileSync(opts.out, `${JSON.stringify(observation, null, 2)}\n`, 'utf8');
}

const [cmd, ...rest] = process.argv.slice(2);
const opts = parseArgs(rest);
if (cmd === 'emit-subject') emitSubject(opts);
else if (cmd === 'write-observation') writeObservation(opts);
else fail(`unknown command: ${cmd ?? ''}`);
