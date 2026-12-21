import { createHash } from 'node:crypto';
import { lstatSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';

const MAX_TRANSPORT_INPUT_BYTES = 16 * 1024 * 1024;
const MAX_TRANSPORT_OUTPUT_BYTES = 16 * 1024 * 1024;

function fail(msg) {
  process.stderr.write(`${msg}\n`);
  process.exit(1);
}

function sha256Buf(buf) {
  return createHash('sha256').update(buf).digest('hex');
}

function cmpAscii(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

function isCleanSingleLine(s) {
  return typeof s === 'string' && s.length > 0 && !/[\0\r\n]/.test(s);
}

function encodeCanonicalTuple(domain, fields) {
  if (!isCleanSingleLine(domain)) {
    fail(`invalid hash domain: ${String(domain)}`);
  }
  const parts = [Buffer.from(`${domain}\n`, 'utf8')];
  for (const field of fields) {
    if (typeof field !== 'string') {
      fail('canonical tuple field must be a string');
    }
    const buf = Buffer.from(field, 'utf8');
    parts.push(Buffer.from(`${buf.length}:`, 'utf8'), buf, Buffer.from('\n', 'utf8'));
  }
  return Buffer.concat(parts);
}

function sha256Tuple(domain, fields) {
  return sha256Buf(encodeCanonicalTuple(domain, fields));
}

function parseArgs(argv) {
  const opts = {};
  for (let i = 0; i < argv.length; i += 2) {
    const k = argv[i];
    const v = argv[i + 1];
    if (!k || !k.startsWith('--') || v === undefined) {
      fail(`invalid argument: ${k ?? ''}`);
    }
    opts[k.slice(2)] = v;
  }
  return opts;
}

function isHex64(s) {
  return typeof s === 'string' && /^[0-9a-f]{64}$/.test(s);
}

function isGitOid(s) {
  return typeof s === 'string' && /^[0-9a-f]{40}([0-9a-f]{24})?$/.test(s);
}

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function isValidKeyName(key) {
  return typeof key === 'string' &&
    /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(key) &&
    !key.includes('..') &&
    !key.endsWith('.');
}

function assertExactKeys(obj, keys, label) {
  if (!isPlainObject(obj)) {
    fail(`${label} must be an object`);
  }
  const actual = Object.keys(obj).sort(cmpAscii);
  const expected = [...keys].sort(cmpAscii);
  if (actual.length !== expected.length || actual.some((k, idx) => k !== expected[idx])) {
    fail(`${label} schema mismatch`);
  }
}

function isSafeRelPath(rel) {
  if (typeof rel !== 'string' || !rel || rel.startsWith('/') || rel.includes('\0') || /\s/.test(rel)) {
    return false;
  }
  return rel.split('/').every((p) => p.length > 0 && p !== '.' && p !== '..');
}

function assertUniqueSafeRelPaths(arr, label) {
  if (!Array.isArray(arr) || arr.length === 0 || !arr.every(isSafeRelPath)) {
    fail(`invalid ${label}`);
  }
  if (new Set(arr).size !== arr.length) {
    fail(`duplicate path in ${label}`);
  }
}

function isCoveredByPaths(targetPath, paths) {
  return paths.some((p) => targetPath === p || targetPath.startsWith(`${p}/`));
}

function validateAssumptions(assumptions, label) {
  assertExactKeys(assumptions, ['input', 'resource', 'premises'], label);
  if (!isCleanSingleLine(assumptions.input) ||
      !isCleanSingleLine(assumptions.resource) ||
      !isCleanSingleLine(assumptions.premises)) {
    fail(`invalid ${label}`);
  }
}

function validatePlatformForTarget(platform, declaredTarget, label) {
  assertExactKeys(platform, ['os', 'arch', 'cpus'], label);
  if (declaredTarget !== 'x86_64-linux') {
    fail(`unsupported declared target: ${declaredTarget}`);
  }
  if (platform.os !== 'Linux' || platform.arch !== 'x86_64') {
    fail(`${label} does not match declared target ${declaredTarget}`);
  }
  if (!Number.isSafeInteger(platform.cpus) || platform.cpus < 1) {
    fail(`invalid ${label}.cpus`);
  }
}

function validateRequiredLawCoverage(wl, id) {
  const required = [
    'framework/connector/bootstrap/src/lib.rt',
    'framework/connector/candidate/src/lib.rt',
    'framework/entry/src/main.rt',
    'framework/entry/proofs/Guarantee.antt',
    ...wl.contract_surface,
  ];
  if (wl.caller !== null) {
    required.push(`${wl.caller}/specs`, `${wl.caller}/src/lib.rt`);
  } else {
    required.push(
      `framework/contracts/${wl.base_crate}/specs`,
      `framework/contracts/${wl.base_crate}/src/lib.rt`,
      'library/specs',
    );
  }
  for (const reqPath of required) {
    if (!isCoveredByPaths(reqPath, wl.law_paths)) {
      fail(`workload ${id} law_paths missing required protected path: ${reqPath}`);
    }
  }
}

function deepEqual(a, b) {
  if (a === b) return true;
  if (typeof a !== typeof b || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  if (Array.isArray(a)) {
    return a.length === b.length && a.every((v, i) => deepEqual(v, b[i]));
  }
  if (typeof a === 'object') {
    const ka = Object.keys(a).sort(cmpAscii);
    const kb = Object.keys(b).sort(cmpAscii);
    return ka.length === kb.length && ka.every((k, i) => k === kb[i] && deepEqual(a[k], b[k]));
  }
  return false;
}

function parseHashManifest(path, label) {
  const raw = readFileSync(path, 'utf8');
  if (!raw) {
    fail(`empty ${label}`);
  }
  const lines = raw.split('\n');
  if (lines[lines.length - 1] !== '') {
    fail(`${label} missing trailing newline`);
  }
  lines.pop();
  if (lines.length === 0) {
    fail(`empty ${label}`);
  }
  const map = new Map();
  for (const line of lines) {
    const m = /^([0-9a-f]{64})  ([^\r\n]+)$/.exec(line);
    if (!m) {
      fail(`invalid line in ${label}`);
    }
    const [, digest, rel] = m;
    if (!isSafeRelPath(rel)) {
      fail(`unsafe relative path in ${label}: ${rel}`);
    }
    if (map.has(rel)) {
      fail(`duplicate path in ${label}: ${rel}`);
    }
    map.set(rel, digest);
  }
  return { raw, map };
}

function loadAndValidatePolicy(policyPath) {
  const raw = readFileSync(policyPath, 'utf8');
  const policy = JSON.parse(raw);
  assertExactKeys(
    policy,
    ['schema', 'default_workload', 'manifest_target_field', 'objective_caller', 'limits', 'workloads'],
    'policy',
  );
  if (policy.schema !== 'evolve.ci.policy.v1') {
    fail('unexpected policy schema');
  }
  if (policy.manifest_target_field !== 'workload') {
    fail('unexpected manifest_target_field');
  }
  if (!isSafeRelPath(policy.objective_caller)) {
    fail('invalid policy objective_caller');
  }
  assertExactKeys(
    policy.limits,
    ['max_budget_secs', 'max_files', 'max_file_bytes', 'max_total_bytes', 'max_manifest_bytes'],
    'policy.limits',
  );
  for (const [k, v] of Object.entries(policy.limits)) {
    if (!Number.isSafeInteger(v) || v <= 0) {
      fail(`invalid policy limit ${k}`);
    }
  }
  if (!isPlainObject(policy.workloads) || Object.keys(policy.workloads).length === 0) {
    fail('policy workloads must be a non-empty object');
  }
  for (const [id, wl] of Object.entries(policy.workloads)) {
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(id)) {
      fail(`invalid workload id: ${id}`);
    }
    assertExactKeys(
      wl,
      [
        'caller',
        'base_crate',
        'declared_target',
        'assumptions',
        'law_module',
        'law_symbol',
        'contract_surface',
        'entry_signature',
        'law_paths',
        'generator',
      ],
      `policy.workloads.${id}`,
    );
    if (wl.caller !== null && !isSafeRelPath(wl.caller)) {
      fail(`invalid caller for workload ${id}`);
    }
    if (typeof wl.base_crate !== 'string' || !/^[a-z][a-z0-9_]*$/.test(wl.base_crate)) {
      fail(`invalid base_crate for workload ${id}`);
    }
    if (wl.declared_target !== 'x86_64-linux') {
      fail(`invalid declared_target for workload ${id}`);
    }
    validateAssumptions(wl.assumptions, `policy.workloads.${id}.assumptions`);
    if (typeof wl.law_module !== 'string' || !/^[A-Za-z][A-Za-z0-9_.]*$/.test(wl.law_module)) {
      fail(`invalid law_module for workload ${id}`);
    }
    if (typeof wl.law_symbol !== 'string' || !/^[A-Za-z_][A-Za-z0-9_-]*$/.test(wl.law_symbol)) {
      fail(`invalid law_symbol for workload ${id}`);
    }
    assertUniqueSafeRelPaths(wl.contract_surface, `policy.workloads.${id}.contract_surface`);
    if (!isCleanSingleLine(wl.entry_signature)) {
      fail(`invalid entry_signature for workload ${id}`);
    }
    assertUniqueSafeRelPaths(wl.law_paths, `policy.workloads.${id}.law_paths`);
    validateRequiredLawCoverage(wl, id);
    if (!isSafeRelPath(wl.generator)) {
      fail(`invalid generator for workload ${id}`);
    }
  }
  if (!Object.prototype.hasOwnProperty.call(policy.workloads, policy.default_workload)) {
    fail('policy default_workload missing from workloads');
  }
  return { policy, sha256: sha256Buf(Buffer.from(raw, 'utf8')) };
}

function cmdValidatePolicy(opts) {
  if (!opts.file) fail('missing --file');
  const { policy, sha256 } = loadAndValidatePolicy(opts.file);
  process.stdout.write(JSON.stringify({
    policy_sha256: sha256,
    default_workload: policy.default_workload,
    manifest_target_field: policy.manifest_target_field,
    objective_caller: policy.objective_caller,
    limits: policy.limits,
  }));
}

function cmdSelectWorkload(opts) {
  if (!opts.policy) fail('missing --policy');
  const { policy, sha256 } = loadAndValidatePolicy(opts.policy);
  let selectedId = policy.default_workload;
  let manifestSha = null;
  if (opts.manifest) {
    const raw = readFileSync(opts.manifest, 'utf8');
    manifestSha = sha256Buf(Buffer.from(raw, 'utf8'));
    const parsed = JSON.parse(raw);
    if (!isPlainObject(parsed)) {
      fail('manifest.json must be a JSON object');
    }
    const keys = Object.keys(parsed);
    const field = policy.manifest_target_field;
    if (keys.some((k) => k !== field)) {
      fail(`manifest.json may only contain "${field}"`);
    }
    if (Object.prototype.hasOwnProperty.call(parsed, field)) {
      if (typeof parsed[field] !== 'string' || !parsed[field]) {
        fail(`manifest.json "${field}" must be a non-empty string`);
      }
      selectedId = parsed[field];
    }
  }
  if (opts.workload) {
    selectedId = opts.workload;
  }
  if (!Object.prototype.hasOwnProperty.call(policy.workloads, selectedId)) {
    fail(`unsupported workload: ${selectedId}`);
  }
  const wl = policy.workloads[selectedId];
  process.stdout.write(JSON.stringify({
    workload: selectedId,
    caller: wl.caller,
    base_crate: wl.base_crate,
    declared_target: wl.declared_target,
    assumptions: wl.assumptions,
    law_module: wl.law_module,
    law_symbol: wl.law_symbol,
    contract_surface: wl.contract_surface,
    entry_signature: wl.entry_signature,
    law_paths: wl.law_paths,
    generator: wl.generator,
    manifest_sha256: manifestSha,
    policy_sha256: sha256,
    objective_caller: policy.objective_caller,
  }));
}

function canonicalManifestSha256(map) {
  const canonical = [...map.entries()]
    .sort((a, b) => cmpAscii(a[0], b[0]))
    .map(([k, v]) => `${v}  ${k}\n`)
    .join('');
  return sha256Buf(Buffer.from(canonical, 'utf8'));
}

function validateDeltaSubmittedPath(rel, baseCrate) {
  if (/^src\/[A-Za-z0-9_]+\.rt$/.test(rel)) {
    if (rel === 'src/lib.rt') {
      fail('delta mode may not replace src/lib.rt');
    }
    return;
  }
  if (/^proofs\/[A-Za-z0-9_]+\.antt$/.test(rel)) {
    if (rel === 'proofs/Impls.antt') {
      fail('delta mode may not replace proofs/Impls.antt');
    }
    if (baseCrate === 'cell' && rel === 'proofs/Chain.antt') {
      fail('delta mode may not replace contract proof proofs/Chain.antt');
    }
    return;
  }
  fail(`disallowed file path in delta submission: ${rel}`);
}

function validateCrateSubmittedFiles(map) {
  if (!map.has('src/lib.rt') || !map.has('proofs/Lib.antt')) {
    fail('crate submission must include src/lib.rt and proofs/Lib.antt');
  }
  for (const rel of map.keys()) {
    const okSrc = /^src\/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.rt$/.test(rel);
    const okAntt = /^(proofs|specs|lemmas)\/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.antt$/.test(rel);
    if (!okSrc && !okAntt) {
      fail(`disallowed file path in crate submission: ${rel}`);
    }
  }
}

function cmdVerifySources(opts) {
  const beforeFile = opts['before-hashes'];
  const afterFile = opts['after-hashes'];
  const submittedFile = opts['submitted-hashes'];
  const mode = opts.mode;
  const baseCrate = opts['base-crate'];
  const connectorFile = opts['connector-hashes'];
  const expectedBeforeFile = opts['expected-before-hashes'];
  if (!beforeFile || !afterFile || !submittedFile || !baseCrate || !['delta', 'crate'].includes(mode)) {
    fail('invalid verify-sources args');
  }
  const before = parseHashManifest(beforeFile, 'before source-hashes.txt');
  const after = parseHashManifest(afterFile, 'after source-hashes.txt');
  const submitted = parseHashManifest(submittedFile, 'submitted-files.txt');

  for (const rel of [...before.map.keys(), ...after.map.keys()]) {
    if (rel === 'manifest.json' || rel.endsWith('/manifest.json')) {
      fail(`manifest.json leaked into linker input: ${rel}`);
    }
  }

  if (expectedBeforeFile) {
    const expectedBefore = parseHashManifest(expectedBeforeFile, 'expected before source-hashes.txt');
    if (before.map.size !== expectedBefore.map.size) {
      fail('before source-hashes.txt file count mismatch against protected sources');
    }
    for (const [rel, digest] of expectedBefore.map.entries()) {
      if (!before.map.has(rel) || before.map.get(rel) !== digest) {
        fail(`before source-hashes.txt mismatch at protected file: ${rel}`);
      }
    }
  }

  const submittedObj = {};
  for (const rel of [...submitted.map.keys()].sort(cmpAscii)) {
    submittedObj[rel] = submitted.map.get(rel);
  }

  if (mode === 'delta') {
    const expectedDelta = new Map();
    for (const [rel, digest] of submitted.map.entries()) {
      validateDeltaSubmittedPath(rel, baseCrate);
      const targetPath = `${baseCrate}/${rel}`;
      if (!after.map.has(targetPath)) {
        fail(`submitted delta module missing from after source-hashes.txt: ${targetPath}`);
      }
      if (after.map.get(targetPath) !== digest) {
        fail(`submitted delta module digest mismatch in after source-hashes.txt: ${targetPath}`);
      }
      expectedDelta.set(targetPath, digest);
    }
    if (before.map.size !== after.map.size) {
      fail('delta build altered source file count');
    }
    for (const [rel, afterDigest] of after.map.entries()) {
      if (!before.map.has(rel)) {
        fail(`unexpected new source file in delta build: ${rel}`);
      }
      if (!expectedDelta.has(rel) && before.map.get(rel) !== afterDigest) {
        fail(`protected source file modified in delta build: ${rel}`);
      }
    }
  } else {
    if (!connectorFile) fail('missing --connector-hashes for crate mode');
    const expectedConn = parseHashManifest(connectorFile, 'expected connector hashes');
    validateCrateSubmittedFiles(submitted.map);
    const seenCandidate = new Set();
    for (const [rel, digest] of submitted.map.entries()) {
      const targetPath = `candidate/${rel}`;
      if (!after.map.has(targetPath)) {
        fail(`submitted crate module missing from after source-hashes.txt: ${targetPath}`);
      }
      if (after.map.get(targetPath) !== digest) {
        fail(`submitted crate module digest mismatch in after source-hashes.txt: ${targetPath}`);
      }
      seenCandidate.add(targetPath);
    }
    const seenConn = new Set();
    for (const [rel, afterDigest] of after.map.entries()) {
      if (rel.startsWith('candidate/')) {
        if (!seenCandidate.has(rel)) {
          fail(`unexpected candidate file in after source-hashes.txt: ${rel}`);
        }
      } else if (rel.startsWith('connector/')) {
        if (!expectedConn.map.has(rel) || expectedConn.map.get(rel) !== afterDigest) {
          fail(`connector file mismatch in after source-hashes.txt: ${rel}`);
        }
        seenConn.add(rel);
      } else {
        if (!before.map.has(rel) || before.map.get(rel) !== afterDigest) {
          fail(`protected source file mismatch in crate build: ${rel}`);
        }
      }
    }
    for (const rel of before.map.keys()) {
      if (!rel.startsWith('connector/') && !after.map.has(rel)) {
        fail(`missing protected source file in crate build: ${rel}`);
      }
    }
    if (seenConn.size !== expectedConn.map.size) {
      fail('connector file count mismatch in crate build');
    }
  }

  process.stdout.write(JSON.stringify({
    before_sha256: canonicalManifestSha256(before.map),
    after_sha256: canonicalManifestSha256(after.map),
    submitted_sha256: canonicalManifestSha256(submitted.map),
    submitted_files: submittedObj,
  }));
}

function cmdVerifyObjectiveSources(opts) {
  if (!opts.file || !opts.expected) fail('invalid verify-objective-sources args');
  const actual = parseHashManifest(opts.file, 'objective source-hashes.txt');
  const expected = parseHashManifest(opts.expected, 'expected objective hashes');
  const expectedTargets = new Set();
  for (const [rel, digest] of expected.map.entries()) {
    const target = `objective/${rel}`;
    if (!actual.map.has(target) || actual.map.get(target) !== digest) {
      fail(`objective source-hashes.txt mismatch at ${target}`);
    }
    expectedTargets.add(target);
  }
  for (const rel of actual.map.keys()) {
    if (rel.startsWith('objective/') && !expectedTargets.has(rel)) {
      fail(`unexpected objective source file: ${rel}`);
    }
  }
  process.stdout.write(JSON.stringify({
    source_hashes_sha256: canonicalManifestSha256(actual.map),
  }));
}

function stripBinPrefix(rel) {
  const prefix = 'bazel-out/k8-fastbuild/bin/';
  return rel.startsWith(prefix) ? rel.slice(prefix.length) : rel;
}

function expectedProofCrates(mode, baseCrate, candMode) {
  if (mode === 'before') {
    return [baseCrate, 'connector', 'cli', 'entry'];
  }
  if (mode === 'after') {
    return candMode === 'crate'
      ? [baseCrate, 'candidate', 'connector', 'cli', 'entry']
      : [baseCrate, 'connector', 'cli', 'entry'];
  }
  return ['objective', 'connector', 'cli', 'entry'];
}

function cmdVerifyProofs(opts) {
  const file = opts.file;
  const evolveSha = opts['evolve-sha'];
  const mode = opts.mode;
  const baseCrate = opts['base-crate'];
  const candMode = opts['candidate-mode'] || 'delta';
  if (!file || !isHex64(evolveSha) || !baseCrate || !['before', 'after', 'objective'].includes(mode) ||
      !['delta', 'crate'].includes(candMode)) {
    fail('invalid verify-proofs args');
  }
  const { raw, map } = parseHashManifest(file, 'proof-hashes.txt');
  const byNorm = new Map();
  for (const [rel, digest] of map.entries()) {
    const norm = stripBinPrefix(rel);
    if (byNorm.has(norm)) {
      fail(`duplicate normalized proof entry: ${norm}`);
    }
    byNorm.set(norm, digest);
  }

  const requiredCrates = expectedProofCrates(mode, baseCrate, candMode);
  const expectedArtifacts = new Set();
  const theorems = {};
  for (const crate of requiredCrates) {
    const exts = crate === 'entry'
      ? ['rtb', 'theorem', 'verdict']
      : ['rti', 'rtb', 'rtc', 'contracts', 'theorem'];
    for (const ext of exts) {
      const p = `${crate}/${crate}.${ext}`;
      if (!byNorm.has(p)) {
        fail(`missing required proof artifact: ${p}`);
      }
      expectedArtifacts.add(p);
    }
    theorems[crate] = byNorm.get(`${crate}/${crate}.theorem`);
  }

  for (const norm of byNorm.keys()) {
    if (!expectedArtifacts.has(norm)) {
      fail(`unexpected proof artifact: ${norm}`);
    }
  }

  const verdictDigest = byNorm.get('entry/entry.verdict');
  if (!verdictDigest || verdictDigest !== evolveSha) {
    fail('verdict digest mismatch against evolve binary');
  }

  const canonicalText = [...byNorm.entries()]
    .sort((a, b) => cmpAscii(a[0], b[0]))
    .map(([k, v]) => `${v}  ${k}\n`)
    .join('');

  process.stdout.write(JSON.stringify({
    proof_hashes_sha256: sha256Buf(Buffer.from(raw, 'utf8')),
    canonical_proof_sha256: sha256Buf(Buffer.from(canonicalText, 'utf8')),
    verdict_sha256: evolveSha,
    theorems,
  }));
}

function splitShellLine(line) {
  const tokens = [];
  let i = 0;
  while (i < line.length) {
    while (i < line.length && (line[i] === ' ' || line[i] === '\t')) i += 1;
    if (i >= line.length) break;
    let tok = '';
    while (i < line.length && line[i] !== ' ' && line[i] !== '\t') {
      const ch = line[i];
      if (ch === '\\') {
        i += 1;
        if (i >= line.length) fail('malformed command line');
        tok += line[i];
        i += 1;
      } else if (ch === '\'') {
        i += 1;
        const start = i;
        while (i < line.length && line[i] !== '\'') i += 1;
        if (i >= line.length) fail('unterminated quote in build-commands.txt');
        tok += line.slice(start, i);
        i += 1;
      } else {
        tok += ch;
        i += 1;
      }
    }
    tokens.push(tok);
  }
  return tokens;
}

function cmdVerifyBuildLog(opts) {
  const file = opts.file;
  const sdkDir = opts['sdk-dir'];
  const mode = opts.mode;
  const baseCrate = opts['base-crate'];
  const candMode = opts['candidate-mode'] || 'delta';
  if (!file || !sdkDir) fail('invalid verify-build-log args');
  if (mode !== undefined && !['before', 'after', 'objective'].includes(mode)) {
    fail('invalid mode in verify-build-log');
  }
  if (!['delta', 'crate'].includes(candMode)) {
    fail('invalid candidate-mode in verify-build-log');
  }
  const cleanSdkDir = sdkDir.length > 1 ? sdkDir.replace(/\/+$/, '') : sdkDir;
  const raw = readFileSync(file, 'utf8');
  const lines = raw.split('\n').filter((l) => l.length > 0);
  if (lines.length === 0) fail('empty build-commands.txt');
  const expectedBin = `${cleanSdkDir}/rattle`;
  let hasVerdict = false;
  let hasTheorem = false;
  const theoremCrates = new Set();
  const normLines = [];
  for (const line of lines) {
    const tokens = splitShellLine(line);
    if (tokens.length < 2) fail('malformed command in build-commands.txt');
    for (const tok of tokens) {
      if (tok.includes('library/implementations') || tok.includes('manifest.json')) {
        fail('disallowed candidate path in build-commands.txt');
      }
    }
    if (tokens[0] !== expectedBin) {
      fail('build command does not invoke pinned rattle compiler');
    }
    if (tokens[1] === 'verdict') {
      if (!tokens.includes('--whole-program') ||
          !tokens.includes('--no-fallback') ||
          !tokens.includes('bazel-out/k8-fastbuild/bin/entry/entry.theorem') ||
          !tokens.includes('bazel-out/k8-fastbuild/bin/entry/entry.verdict')) {
        fail('verdict command missing required whole-program flags or artifacts');
      }
      hasVerdict = true;
    }
    if (tokens[1] === 'theorem') {
      hasTheorem = true;
      const cnIdx = tokens.indexOf('--crate-name');
      if (cnIdx !== -1 && cnIdx + 1 < tokens.length) {
        theoremCrates.add(tokens[cnIdx + 1]);
      }
    }
    const normTokens = tokens.map((tok) => tok.split(cleanSdkDir).join('PINNED_SDK'));
    normLines.push(JSON.stringify(normTokens));
  }
  if (!hasVerdict || !hasTheorem) {
    fail('build-commands.txt missing required theorem or verdict step');
  }
  if (mode && baseCrate) {
    for (const crate of expectedProofCrates(mode, baseCrate, candMode)) {
      if (!theoremCrates.has(crate)) {
        fail(`build-commands.txt missing theorem step for crate ${crate}`);
      }
    }
  }
  process.stdout.write(JSON.stringify({
    commands_sha256: sha256Buf(Buffer.from(`${normLines.join('\n')}\n`, 'utf8')),
    raw_commands_sha256: sha256Buf(Buffer.from(raw, 'utf8')),
    step_count: lines.length,
  }));
}

function validateMeasurementParameters(params) {
  assertExactKeys(
    params,
    ['warmup_pairs', 'paired_trials', 'pairing', 'timeout_seconds', 'deadline_seconds', 'max_input_bytes'],
    'measurement.parameters',
  );
  if (!Number.isSafeInteger(params.warmup_pairs) || params.warmup_pairs < 1) {
    fail('measurement must have positive warmup_pairs');
  }
  if (params.paired_trials !== 3) {
    fail('measurement must have exactly 3 paired_trials');
  }
  if (params.pairing !== 'alternating') {
    fail('measurement pairing must be alternating');
  }
  if (typeof params.timeout_seconds !== 'number' || !Number.isFinite(params.timeout_seconds) ||
      params.timeout_seconds <= 0 || params.timeout_seconds > 10) {
    fail('invalid measurement timeout_seconds');
  }
  if (typeof params.deadline_seconds !== 'number' || !Number.isFinite(params.deadline_seconds) ||
      params.deadline_seconds <= 0) {
    fail('invalid measurement deadline_seconds');
  }
  if (!Number.isSafeInteger(params.max_input_bytes) || params.max_input_bytes <= 0 ||
      params.max_input_bytes > MAX_TRANSPORT_INPUT_BYTES) {
    fail('invalid measurement max_input_bytes');
  }
}

function validateMeasurementDiagnostics(diag, resultSha, resultBytes) {
  assertExactKeys(
    diag,
    ['exit_codes_ok', 'outputs_identical', 'result_sha256', 'result_bytes', 'baseline_stderr_bytes', 'candidate_stderr_bytes'],
    'measurement.diagnostics',
  );
  if (diag.exit_codes_ok !== true || diag.outputs_identical !== true) {
    fail('measurement diagnostics failed');
  }
  if (!Number.isSafeInteger(diag.result_bytes) || diag.result_bytes <= 0 ||
      diag.result_bytes > MAX_TRANSPORT_OUTPUT_BYTES) {
    fail('invalid measurement diagnostics result_bytes');
  }
  if (diag.result_sha256 !== resultSha || diag.result_bytes !== resultBytes) {
    fail('measurement result mismatch against recalculated output');
  }
  if (!Number.isSafeInteger(diag.baseline_stderr_bytes) || diag.baseline_stderr_bytes < 0 ||
      !Number.isSafeInteger(diag.candidate_stderr_bytes) || diag.candidate_stderr_bytes < 0) {
    fail('invalid measurement stderr byte counts');
  }
}

function validateMeasurementTrials(trials) {
  if (!Array.isArray(trials) || trials.length !== 3) {
    fail('measurement trials must contain exactly 3 pairs');
  }
  for (let i = 0; i < 3; i += 1) {
    const t = trials[i];
    assertExactKeys(t, ['pair', 'baseline_ns', 'candidate_ns', 'baseline_exit', 'candidate_exit'], `measurement.trials[${i}]`);
    if (t.pair !== i + 1 || t.baseline_exit !== 0 || t.candidate_exit !== 0) {
      fail(`invalid trial pair or exit code at index ${i}`);
    }
    if (!Number.isSafeInteger(t.baseline_ns) || t.baseline_ns <= 0 ||
        !Number.isSafeInteger(t.candidate_ns) || t.candidate_ns <= 0) {
      fail(`invalid trial timings at index ${i}`);
    }
  }
}

function cmdVerifyMeasurement(opts) {
  const measPath = opts.measurement;
  const metaPath = opts['workload-meta'];
  const beforeSha = opts['before-sha'];
  const afterSha = opts['after-sha'];
  const resultSha = opts['result-sha'];
  const resultBytes = Number(opts['result-bytes']);
  const wireOut = opts['wire-out'];
  const expectedWorkloadId = opts['workload-id'];
  const declaredTarget = opts['declared-target'] ?? 'x86_64-linux';
  if (!measPath || !metaPath || !isHex64(beforeSha) || !isHex64(afterSha) || !isHex64(resultSha) ||
      !Number.isSafeInteger(resultBytes) || resultBytes <= 0 || resultBytes > MAX_TRANSPORT_OUTPUT_BYTES || !wireOut) {
    fail('invalid verify-measurement args');
  }
  if (beforeSha === afterSha) {
    fail('baseline and candidate artifact digests must be distinct');
  }

  const rawMeas = readFileSync(measPath, 'utf8');
  const m = JSON.parse(rawMeas);
  const wmeta = JSON.parse(readFileSync(metaPath, 'utf8'));

  if (expectedWorkloadId && wmeta.id !== expectedWorkloadId) {
    fail('protected workload metadata id mismatch');
  }

  assertExactKeys(m, ['schema', 'target', 'parameters', 'workload', 'diagnostics', 'trials'], 'measurement');
  if (m.schema !== 'evolve.bench.paired.v2') {
    fail('unexpected measurement schema');
  }

  assertExactKeys(m.target, ['os', 'arch', 'cpus', 'baseline_sha256', 'candidate_sha256'], 'measurement.target');
  validatePlatformForTarget(
    { os: m.target.os, arch: m.target.arch, cpus: m.target.cpus },
    declaredTarget,
    'measurement.target',
  );
  if (m.target.baseline_sha256 !== beforeSha || m.target.candidate_sha256 !== afterSha) {
    fail('measurement artifact sha256 mismatch');
  }

  validateMeasurementParameters(m.parameters);

  assertExactKeys(m.workload, ['id', 'input_sha256', 'input_bytes', 'metadata'], 'measurement.workload');
  if (m.workload.id !== wmeta.id || m.workload.input_sha256 !== wmeta.input_sha256 ||
      m.workload.input_bytes !== wmeta.input_bytes) {
    fail('measurement workload mismatch against protected workload');
  }
  if (!Number.isSafeInteger(m.workload.input_bytes) || m.workload.input_bytes <= 0 ||
      m.workload.input_bytes > MAX_TRANSPORT_INPUT_BYTES ||
      m.workload.input_bytes > m.parameters.max_input_bytes) {
    fail('invalid measurement workload input_bytes');
  }
  if (wmeta.expected_output_bytes !== undefined &&
      (!Number.isSafeInteger(wmeta.expected_output_bytes) || wmeta.expected_output_bytes <= 0 ||
       wmeta.expected_output_bytes > MAX_TRANSPORT_OUTPUT_BYTES || wmeta.expected_output_bytes !== resultBytes)) {
    fail('invalid workload expected_output_bytes');
  }
  if (!deepEqual(m.workload.metadata, wmeta)) {
    fail('measurement workload.metadata mismatch against protected workload');
  }

  validateMeasurementDiagnostics(m.diagnostics, resultSha, resultBytes);
  validateMeasurementTrials(m.trials);

  const wireBuf = Buffer.alloc(48);
  for (let i = 0; i < 3; i += 1) {
    const t = m.trials[i];
    wireBuf.writeBigUInt64LE(BigInt(t.baseline_ns), i * 16);
    wireBuf.writeBigUInt64LE(BigInt(t.candidate_ns), i * 16 + 8);
  }
  writeFileSync(wireOut, wireBuf);

  process.stdout.write(JSON.stringify({
    schema: m.schema,
    measurement_sha256: sha256Buf(Buffer.from(rawMeas, 'utf8')),
    platform: { os: m.target.os, arch: m.target.arch, cpus: m.target.cpus },
    parameters: m.parameters,
    workload: {
      id: m.workload.id,
      input_sha256: m.workload.input_sha256,
      input_bytes: m.workload.input_bytes,
      result_sha256: resultSha,
      result_bytes: resultBytes,
    },
    diagnostics: m.diagnostics,
    trials: m.trials,
  }));
}

function cmdCheckObjectiveByte(opts) {
  if (!opts.file) fail('invalid check-objective-byte args');
  const buf = readFileSync(opts.file);
  if (buf.length !== 1) {
    fail(`objective output must be exactly 1 byte, got ${buf.length}`);
  }
  if (buf[0] === 0x01) {
    return;
  }
  if (buf[0] === 0x00) {
    fail('objective rejected measured result');
  }
  fail(`unexpected objective output byte: 0x${buf[0].toString(16).padStart(2, '0')}`);
}

function validateTheoremsMap(theorems, expectedCrates, label) {
  if (!isPlainObject(theorems)) {
    fail(`${label} must be an object`);
  }
  assertExactKeys(theorems, expectedCrates, label);
  for (const crate of expectedCrates) {
    if (!isHex64(theorems[crate])) {
      fail(`invalid theorem digest in ${label}.${crate}`);
    }
  }
}

function validateSubmittedFilesMap(files, expectedSha) {
  if (!isPlainObject(files) || Object.keys(files).length === 0) {
    fail('source.submitted_files must be a non-empty object');
  }
  const map = new Map();
  for (const [rel, digest] of Object.entries(files)) {
    if (!isSafeRelPath(rel)) {
      fail(`unsafe submitted file path: ${rel}`);
    }
    if (!isHex64(digest)) {
      fail(`invalid submitted file digest for ${rel}`);
    }
    map.set(rel, digest);
  }
  if (canonicalManifestSha256(map) !== expectedSha) {
    fail('source.submitted_files does not match source.submitted_sha256');
  }
}

function computeRequiresKeyV3(lawSha256, target) {
  const sortedSurface = [...target.contract_surface].sort(cmpAscii);
  return sha256Tuple('evolve.requires.v3', [
    lawSha256,
    target.law_module,
    target.law_symbol,
    target.caller ?? '',
    target.base_crate,
    target.entry_signature,
    String(sortedSurface.length),
    ...sortedSurface,
    target.declared_target,
    target.assumptions.input,
    target.assumptions.resource,
    target.assumptions.premises,
  ]);
}

function computeMemberV3(lawSha256, requiresKey, artifactSha256) {
  return sha256Tuple('evolve.member.v3', [
    lawSha256,
    requiresKey,
    artifactSha256,
  ]);
}

function computeLawSha256(repoRoot, lawPaths) {
  let rootSt;
  try {
    rootSt = lstatSync(repoRoot);
  } catch {
    fail(`missing repo root: ${repoRoot}`);
  }
  if (rootSt.isSymbolicLink() || !rootSt.isDirectory()) {
    fail(`invalid repo root: ${repoRoot}`);
  }
  const files = new Map();
  function walk(fullPath, relPath) {
    let st;
    try {
      st = lstatSync(fullPath);
    } catch {
      fail(`missing law path: ${relPath}`);
    }
    if (st.isSymbolicLink()) {
      fail(`disallowed symlink in law path: ${relPath}`);
    }
    if (st.isFile()) {
      if (relPath.endsWith('.antt') || relPath.endsWith('.rt')) {
        files.set(relPath, sha256Buf(readFileSync(fullPath)));
      }
      return;
    }
    if (!st.isDirectory()) {
      fail(`disallowed file type in law path: ${relPath}`);
    }
    for (const name of readdirSync(fullPath).sort(cmpAscii)) {
      walk(`${fullPath}/${name}`, `${relPath}/${name}`);
    }
  }
  for (const lp of lawPaths) {
    const parts = lp.split('/');
    let cur = repoRoot;
    for (let i = 0; i < parts.length - 1; i += 1) {
      cur = `${cur}/${parts[i]}`;
      let st;
      try {
        st = lstatSync(cur);
      } catch {
        fail(`missing law path parent: ${lp}`);
      }
      if (st.isSymbolicLink() || !st.isDirectory()) {
        fail(`invalid law path parent: ${lp}`);
      }
    }
    walk(`${repoRoot}/${lp}`, lp);
  }
  if (files.size === 0) {
    fail('empty law files');
  }
  return canonicalManifestSha256(files);
}

function cmdWriteIdentity(opts) {
  if (!opts.policy || !opts.caller || !opts['repo-root'] || !opts.out) {
    fail('invalid write-identity args');
  }
  if (!isSafeRelPath(opts.caller)) {
    fail('invalid caller path');
  }
  const { policy, sha256: policySha256 } = loadAndValidatePolicy(opts.policy);
  const matches = Object.entries(policy.workloads).filter(([, wl]) => wl.caller === opts.caller);
  if (matches.length !== 1) {
    fail(`expected unique workload for caller ${opts.caller}, found ${matches.length}`);
  }
  const [workloadId, wl] = matches[0];
  const sortedSurface = [...wl.contract_surface].sort(cmpAscii);
  const sortedLawPaths = [...wl.law_paths].sort(cmpAscii);
  const lawSha256 = computeLawSha256(opts['repo-root'], sortedLawPaths);
  const requiresKey = computeRequiresKeyV3(lawSha256, wl);
  const identity = {
    schema: 'evolve.caller.identity.v1',
    workload: workloadId,
    caller: wl.caller,
    base_crate: wl.base_crate,
    declared_target: wl.declared_target,
    assumptions: wl.assumptions,
    law_module: wl.law_module,
    law_symbol: wl.law_symbol,
    entry_signature: wl.entry_signature,
    contract_surface: sortedSurface,
    law_paths: sortedLawPaths,
    policy_sha256: policySha256,
    law: lawSha256,
    requires_key: requiresKey,
  };
  writeFileSync(opts.out, `${JSON.stringify(identity, null, 2)}\n`, { encoding: 'utf8', mode: 0o600 });
}

function cmdWriteReceipt(opts) {
  if (!opts.input || !opts.out) fail('invalid write-receipt args');
  const d = JSON.parse(readFileSync(opts.input, 'utf8'));

  assertExactKeys(
    d,
    [
      'base',
      'head',
      'tree',
      'base_tree',
      'key',
      'deadline_epoch',
      'policy_sha256',
      'law_sha256',
      'law_paths',
      'generator_sha256',
      'target',
      'toolchain',
      'source',
      'proof',
      'build',
      'measurement',
    ],
    'receipt-input',
  );

  if (!isGitOid(d.base) || !isGitOid(d.head) || !isGitOid(d.tree) || !isGitOid(d.base_tree)) {
    fail('invalid git OIDs in receipt input');
  }
  if (d.base === d.head) {
    fail('base and head commits must differ');
  }
  if (!isValidKeyName(d.key)) {
    fail('invalid key in receipt input');
  }
  if (!Number.isSafeInteger(d.deadline_epoch) || d.deadline_epoch <= 0) {
    fail('invalid deadline_epoch in receipt input');
  }

  assertExactKeys(
    d.target,
    [
      'workload',
      'caller',
      'base_crate',
      'mode',
      'declared_target',
      'assumptions',
      'law_module',
      'law_symbol',
      'contract_surface',
      'entry_signature',
      'generator',
      'objective_caller',
      'manifest_sha256',
    ],
    'target',
  );
  assertExactKeys(
    d.toolchain,
    ['sdk_release_sha256', 'rattle_compiler_sha256', 'rattle_source_sha256'],
    'toolchain',
  );
  assertExactKeys(
    d.source,
    ['before_sha256', 'after_sha256', 'objective_sha256', 'submitted_sha256', 'submitted_files'],
    'source',
  );
  assertExactKeys(
    d.proof,
    [
      'before_sha256',
      'after_sha256',
      'objective_sha256',
      'before_verdict_sha256',
      'after_verdict_sha256',
      'objective_verdict_sha256',
      'before_theorems',
      'after_theorems',
      'objective_theorems',
    ],
    'proof',
  );
  assertExactKeys(
    d.build,
    [
      'before_commands_sha256',
      'after_commands_sha256',
      'objective_commands_sha256',
      'before_artifact_sha256',
      'after_artifact_sha256',
      'objective_artifact_sha256',
    ],
    'build',
  );

  for (const [label, val] of [
    ['law_sha256', d.law_sha256],
    ['policy_sha256', d.policy_sha256],
    ['generator_sha256', d.generator_sha256],
    ['sdk_release_sha256', d.toolchain.sdk_release_sha256],
    ['rattle_compiler_sha256', d.toolchain.rattle_compiler_sha256],
    ['rattle_source_sha256', d.toolchain.rattle_source_sha256],
    ['source.before_sha256', d.source.before_sha256],
    ['source.after_sha256', d.source.after_sha256],
    ['source.objective_sha256', d.source.objective_sha256],
    ['source.submitted_sha256', d.source.submitted_sha256],
    ['proof.before_sha256', d.proof.before_sha256],
    ['proof.after_sha256', d.proof.after_sha256],
    ['proof.objective_sha256', d.proof.objective_sha256],
    ['proof.before_verdict_sha256', d.proof.before_verdict_sha256],
    ['proof.after_verdict_sha256', d.proof.after_verdict_sha256],
    ['proof.objective_verdict_sha256', d.proof.objective_verdict_sha256],
    ['build.before_commands_sha256', d.build.before_commands_sha256],
    ['build.after_commands_sha256', d.build.after_commands_sha256],
    ['build.objective_commands_sha256', d.build.objective_commands_sha256],
    ['build.before_artifact_sha256', d.build.before_artifact_sha256],
    ['build.after_artifact_sha256', d.build.after_artifact_sha256],
    ['build.objective_artifact_sha256', d.build.objective_artifact_sha256],
  ]) {
    if (!isHex64(val)) fail(`invalid SHA256 for ${label}`);
  }
  if (d.build.before_artifact_sha256 === d.build.after_artifact_sha256) {
    fail('baseline and candidate artifact digests must be distinct');
  }
  if (d.proof.before_verdict_sha256 !== d.build.before_artifact_sha256) {
    fail('baseline verdict digest mismatch');
  }
  if (d.proof.after_verdict_sha256 !== d.build.after_artifact_sha256) {
    fail('candidate verdict digest mismatch');
  }
  if (d.proof.objective_verdict_sha256 !== d.build.objective_artifact_sha256) {
    fail('objective verdict digest mismatch');
  }

  if (typeof d.target.workload !== 'string' || !/^[a-z0-9][a-z0-9._-]{0,63}$/.test(d.target.workload)) {
    fail('invalid target workload');
  }
  if (d.target.caller !== null && !isSafeRelPath(d.target.caller)) {
    fail('invalid target caller');
  }
  if (typeof d.target.base_crate !== 'string' || !/^[a-z][a-z0-9_]*$/.test(d.target.base_crate)) {
    fail('invalid target base_crate');
  }
  if (!['delta', 'crate'].includes(d.target.mode)) {
    fail('invalid target mode');
  }
  if (typeof d.target.declared_target !== 'string' || d.target.declared_target !== 'x86_64-linux') {
    fail(`unsupported or missing declared target: ${String(d.target.declared_target)}`);
  }
  validateAssumptions(d.target.assumptions, 'target.assumptions');
  if (typeof d.target.law_module !== 'string' || !/^[A-Za-z][A-Za-z0-9_.]*$/.test(d.target.law_module)) {
    fail('invalid target law_module');
  }
  if (typeof d.target.law_symbol !== 'string' || !/^[A-Za-z_][A-Za-z0-9_-]*$/.test(d.target.law_symbol)) {
    fail('invalid target law_symbol');
  }
  assertUniqueSafeRelPaths(d.target.contract_surface, 'target.contract_surface');
  if (!isCleanSingleLine(d.target.entry_signature)) {
    fail('invalid target entry_signature');
  }
  if (!isSafeRelPath(d.target.generator) || !isSafeRelPath(d.target.objective_caller)) {
    fail('invalid target generator or objective_caller');
  }
  if (d.target.manifest_sha256 !== null && !isHex64(d.target.manifest_sha256)) {
    fail('invalid target manifest_sha256');
  }
  assertUniqueSafeRelPaths(d.law_paths, 'law_paths');
  validateRequiredLawCoverage(
    {
      caller: d.target.caller,
      base_crate: d.target.base_crate,
      contract_surface: d.target.contract_surface,
      law_paths: d.law_paths,
    },
    d.target.workload,
  );

  validateSubmittedFilesMap(d.source.submitted_files, d.source.submitted_sha256);
  validateTheoremsMap(
    d.proof.before_theorems,
    expectedProofCrates('before', d.target.base_crate, 'delta'),
    'proof.before_theorems',
  );
  validateTheoremsMap(
    d.proof.after_theorems,
    expectedProofCrates('after', d.target.base_crate, d.target.mode),
    'proof.after_theorems',
  );
  validateTheoremsMap(
    d.proof.objective_theorems,
    expectedProofCrates('objective', 'objective', 'delta'),
    'proof.objective_theorems',
  );

  assertExactKeys(
    d.measurement,
    ['schema', 'measurement_sha256', 'platform', 'parameters', 'workload', 'diagnostics', 'trials'],
    'measurement',
  );
  if (d.measurement.schema !== 'evolve.bench.paired.v2' || !isHex64(d.measurement.measurement_sha256)) {
    fail('invalid measurement header in receipt input');
  }
  validatePlatformForTarget(d.measurement.platform, d.target.declared_target, 'measurement.platform');
  validateMeasurementParameters(d.measurement.parameters);
  assertExactKeys(
    d.measurement.workload,
    ['id', 'input_sha256', 'input_bytes', 'result_sha256', 'result_bytes'],
    'measurement.workload',
  );
  if (d.measurement.workload.id !== d.target.workload) {
    fail('measurement workload id mismatch against target workload');
  }
  if (!isHex64(d.measurement.workload.input_sha256) || !isHex64(d.measurement.workload.result_sha256) ||
      !Number.isSafeInteger(d.measurement.workload.input_bytes) || d.measurement.workload.input_bytes <= 0 ||
      d.measurement.workload.input_bytes > MAX_TRANSPORT_INPUT_BYTES ||
      d.measurement.workload.input_bytes > d.measurement.parameters.max_input_bytes ||
      !Number.isSafeInteger(d.measurement.workload.result_bytes) || d.measurement.workload.result_bytes <= 0 ||
      d.measurement.workload.result_bytes > MAX_TRANSPORT_OUTPUT_BYTES) {
    fail('invalid measurement workload details');
  }
  validateMeasurementDiagnostics(
    d.measurement.diagnostics,
    d.measurement.workload.result_sha256,
    d.measurement.workload.result_bytes,
  );
  validateMeasurementTrials(d.measurement.trials);

  const sortedSurface = [...d.target.contract_surface].sort(cmpAscii);
  const sortedLawPaths = [...d.law_paths].sort(cmpAscii);
  const libraryCrates = ['core', 'os', 'access', 'global', 'alloc', 'heap', 'std'];

  const requiresKey = computeRequiresKeyV3(d.law_sha256, d.target);

  const memberDigest = computeMemberV3(d.law_sha256, requiresKey, d.build.after_artifact_sha256);

  const targetDigest = sha256Tuple('evolve.target.v1', [
    d.target.workload,
    d.target.caller ?? '',
    d.target.base_crate,
    d.target.mode,
    d.target.declared_target,
    d.target.assumptions.input,
    d.target.assumptions.resource,
    d.target.assumptions.premises,
    d.target.entry_signature,
    String(sortedSurface.length),
    ...sortedSurface,
    d.target.manifest_sha256 ?? '',
    d.policy_sha256,
    d.measurement.platform.os,
    d.measurement.platform.arch,
    String(d.measurement.platform.cpus),
  ]);

  const afterTheoremFields = Object.keys(d.proof.after_theorems)
    .sort(cmpAscii)
    .flatMap((crate) => [crate, d.proof.after_theorems[crate]]);

  const dependenciesDigest = sha256Tuple('evolve.dependencies.v1', [
    d.target.base_crate,
    d.target.caller ?? '',
    String(libraryCrates.length),
    ...libraryCrates,
    d.toolchain.sdk_release_sha256,
    d.toolchain.rattle_compiler_sha256,
    d.toolchain.rattle_source_sha256,
    String(Object.keys(d.proof.after_theorems).length),
    ...afterTheoremFields,
  ]);

  const packageDigest = sha256Tuple('evolve.package.v2', [
    memberDigest,
    d.key,
    d.target.mode,
    targetDigest,
    d.law_sha256,
    requiresKey,
    d.source.before_sha256,
    d.source.after_sha256,
    d.source.submitted_sha256,
    d.proof.after_sha256,
    d.proof.after_verdict_sha256,
    dependenciesDigest,
    d.build.after_commands_sha256,
    d.build.after_artifact_sha256,
  ]);

  const receipt = {
    schema: 'evolve.ci.receipt.v1',
    qualification: {
      level: 'local_qualification',
      authenticated_publication: false,
      challenge_verified: false,
    },
    base: d.base,
    head: d.head,
    tree: d.tree,
    base_tree: d.base_tree,
    key: d.key,
    target: {
      workload: d.target.workload,
      caller: d.target.caller,
      base_crate: d.target.base_crate,
      mode: d.target.mode,
      declared_target: d.target.declared_target,
      assumptions: d.target.assumptions,
      entry_signature: d.target.entry_signature,
      contract_surface: sortedSurface,
      manifest_sha256: d.target.manifest_sha256,
      policy_sha256: d.policy_sha256,
      platform: d.measurement.platform,
      sha256: targetDigest,
    },
    law: {
      module: d.target.law_module,
      symbol: d.target.law_symbol,
      sha256: d.law_sha256,
      paths: sortedLawPaths,
    },
    provider: {
      key: d.key,
      mode: d.target.mode,
      package_sha256: packageDigest,
      files: d.source.submitted_files,
    },
    source: {
      before_sha256: d.source.before_sha256,
      after_sha256: d.source.after_sha256,
      objective_sha256: d.source.objective_sha256,
      submitted_sha256: d.source.submitted_sha256,
    },
    proof: {
      before_sha256: d.proof.before_sha256,
      after_sha256: d.proof.after_sha256,
      objective_sha256: d.proof.objective_sha256,
      before_verdict_sha256: d.proof.before_verdict_sha256,
      after_verdict_sha256: d.proof.after_verdict_sha256,
      objective_verdict_sha256: d.proof.objective_verdict_sha256,
      before_theorems: d.proof.before_theorems,
      after_theorems: d.proof.after_theorems,
      objective_theorems: d.proof.objective_theorems,
    },
    build: {
      before_commands_sha256: d.build.before_commands_sha256,
      after_commands_sha256: d.build.after_commands_sha256,
      objective_commands_sha256: d.build.objective_commands_sha256,
      before_artifact_sha256: d.build.before_artifact_sha256,
      after_artifact_sha256: d.build.after_artifact_sha256,
      objective_artifact_sha256: d.build.objective_artifact_sha256,
      deadline_epoch: d.deadline_epoch,
    },
    toolchain: d.toolchain,
    dependencies: {
      base_crate: d.target.base_crate,
      caller: d.target.caller,
      library_crates: libraryCrates,
      cli_source_sha256: d.toolchain.rattle_source_sha256,
      sdk_release_sha256: d.toolchain.sdk_release_sha256,
      rattle_compiler_sha256: d.toolchain.rattle_compiler_sha256,
      theorems: d.proof.after_theorems,
      sha256: dependenciesDigest,
    },
    predecessor: {
      source_sha256: d.source.before_sha256,
      proof_sha256: d.proof.before_sha256,
      verdict_sha256: d.proof.before_verdict_sha256,
      theorems: d.proof.before_theorems,
      commands_sha256: d.build.before_commands_sha256,
      artifact_sha256: d.build.before_artifact_sha256,
    },
    benchmark: {
      schema: d.measurement.schema,
      workload_id: d.measurement.workload.id,
      generator: d.target.generator,
      generator_sha256: d.generator_sha256,
      input_sha256: d.measurement.workload.input_sha256,
      input_bytes: d.measurement.workload.input_bytes,
      result_sha256: d.measurement.workload.result_sha256,
      result_bytes: d.measurement.workload.result_bytes,
      measurement_sha256: d.measurement.measurement_sha256,
      platform: d.measurement.platform,
      parameters: d.measurement.parameters,
      diagnostics: d.measurement.diagnostics,
      trials: d.measurement.trials,
      deadline_epoch: d.deadline_epoch,
      objective: {
        caller: d.target.objective_caller,
        artifact_sha256: d.build.objective_artifact_sha256,
        proof_sha256: d.proof.objective_sha256,
        verdict_byte: '01',
      },
    },
    registry: {
      member: memberDigest,
      law: d.law_sha256,
      proof: d.proof.after_sha256,
      artifact: d.build.after_artifact_sha256,
      requires_key: requiresKey,
    },
  };
  writeFileSync(opts.out, `${JSON.stringify(receipt, null, 2)}\n`, 'utf8');
}

const [cmd, ...rest] = process.argv.slice(2);
const opts = parseArgs(rest);
if (cmd === 'validate-policy') cmdValidatePolicy(opts);
else if (cmd === 'select-workload') cmdSelectWorkload(opts);
else if (cmd === 'verify-sources') cmdVerifySources(opts);
else if (cmd === 'verify-objective-sources') cmdVerifyObjectiveSources(opts);
else if (cmd === 'verify-proofs') cmdVerifyProofs(opts);
else if (cmd === 'verify-build-log') cmdVerifyBuildLog(opts);
else if (cmd === 'verify-measurement') cmdVerifyMeasurement(opts);
else if (cmd === 'check-objective-byte') cmdCheckObjectiveByte(opts);
else if (cmd === 'write-identity') cmdWriteIdentity(opts);
else if (cmd === 'write-receipt') cmdWriteReceipt(opts);
else fail(`unknown command: ${cmd ?? ''}`);
