#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const MAX_INPUT_BYTES = 16 * 1024 * 1024;
const MAX_OUTPUT_BYTES = 16 * 1024 * 1024;
const OP_BIND = 0x03;
const TAG_ENTRY = 0x01;
const TAG_EVIDENCE = 0x02;

function key32(tag) {
  return createHash('sha256').update(tag, 'utf8').digest();
}

function encodeEntry(e) {
  return Buffer.concat([e.member, e.law, e.proof, e.artifact, e.requiresKey]);
}

function encodeEvidence(ev) {
  return Buffer.concat([ev.member, ev.requiresKey, ev.artifact]);
}

function parseArgs(argv) {
  const opts = {
    out: null,
    metaOut: null,
    entries: 72_000,
    evidence: 18_000,
    laws: 4,
    matchEntryIndex: 71_995,
    matchEvidenceIndex: 17_997,
    id: 'registry-bind-v1',
  };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    const v = argv[i + 1];
    if (k === '--out') { opts.out = v; i += 1; }
    else if (k === '--meta-out') { opts.metaOut = v; i += 1; }
    else if (k === '--entries') { opts.entries = Number(v); i += 1; }
    else if (k === '--evidence') { opts.evidence = Number(v); i += 1; }
    else if (k === '--laws') { opts.laws = Number(v); i += 1; }
    else if (k === '--match-entry-index') { opts.matchEntryIndex = Number(v); i += 1; }
    else if (k === '--match-evidence-index') { opts.matchEvidenceIndex = Number(v); i += 1; }
    else if (k === '--id') { opts.id = v; i += 1; }
    else { throw new Error(`unknown argument: ${k}`); }
  }
  if (!opts.out) throw new Error('--out is required');
  if (!Number.isInteger(opts.entries) || opts.entries < 2) throw new Error('invalid --entries');
  if (!Number.isInteger(opts.evidence) || opts.evidence < 1) throw new Error('invalid --evidence');
  if (!Number.isInteger(opts.laws) || opts.laws < 1) throw new Error('invalid --laws');
  if (!Number.isInteger(opts.matchEntryIndex) || opts.matchEntryIndex < 0 || opts.matchEntryIndex >= opts.entries) {
    throw new Error('invalid --match-entry-index');
  }
  if (!Number.isInteger(opts.matchEvidenceIndex) || opts.matchEvidenceIndex < 0 || opts.matchEvidenceIndex >= opts.evidence) {
    throw new Error('invalid --match-evidence-index');
  }
  return opts;
}

function buildWorkload(opts) {
  const lawKeys = new Array(opts.laws);
  for (let i = 0; i < opts.laws; i += 1) {
    lawKeys[i] = key32(`evolve.bench.registry.law:${i}`);
  }
  const targetLaw = lawKeys[0];

  const entries = new Array(opts.entries);
  for (let i = 0; i < opts.entries; i += 1) {
    entries[i] = {
      member: key32(`evolve.bench.registry.member:${i}`),
      law: i === opts.matchEntryIndex ? targetLaw : lawKeys[i % opts.laws],
      proof: key32(`evolve.bench.registry.proof:${i}`),
      artifact: key32(`evolve.bench.registry.artifact:${i}`),
      requiresKey: key32(`evolve.bench.registry.requires:${i}`),
    };
  }
  const selected = entries[opts.matchEntryIndex];

  const evidences = new Array(opts.evidence);
  for (let j = 0; j < opts.evidence; j += 1) {
    if (j === opts.matchEvidenceIndex) {
      evidences[j] = {
        member: selected.member,
        requiresKey: selected.requiresKey,
        artifact: selected.artifact,
      };
    } else if (j % 3 === 0) {
      evidences[j] = {
        member: selected.member,
        requiresKey: selected.requiresKey,
        artifact: key32(`evolve.bench.registry.mismatch_artifact:${j}`),
      };
    } else if (j % 3 === 1) {
      evidences[j] = {
        member: selected.member,
        requiresKey: key32(`evolve.bench.registry.mismatch_requires:${j}`),
        artifact: selected.artifact,
      };
    } else {
      const otherIdx = j % opts.entries === opts.matchEntryIndex ? (j + 1) % opts.entries : j % opts.entries;
      const other = entries[otherIdx];
      evidences[j] = {
        member: other.member,
        requiresKey: other.requiresKey,
        artifact: other.artifact,
      };
    }
  }

  const header = Buffer.concat([Buffer.from([OP_BIND]), targetLaw, encodeEntry(selected)]);
  const totalBytes = header.length + opts.entries * 161 + opts.evidence * 97;
  if (totalBytes > MAX_INPUT_BYTES) {
    throw new Error(`generated stream ${totalBytes} exceeds limit ${MAX_INPUT_BYTES}`);
  }

  const chunks = [header];
  const stride = Math.max(1, Math.floor(opts.entries / opts.evidence));
  let evCursor = 0;
  for (let i = 0; i < opts.entries; i += 1) {
    chunks.push(Buffer.from([TAG_ENTRY]), encodeEntry(entries[i]));
    if (evCursor < opts.evidence && (i + 1) % stride === 0) {
      chunks.push(Buffer.from([TAG_EVIDENCE]), encodeEvidence(evidences[evCursor]));
      evCursor += 1;
    }
  }
  while (evCursor < opts.evidence) {
    chunks.push(Buffer.from([TAG_EVIDENCE]), encodeEvidence(evidences[evCursor]));
    evCursor += 1;
  }

  const stream = Buffer.concat(chunks);
  if (stream.length > MAX_INPUT_BYTES) {
    throw new Error(`generated stream ${stream.length} exceeds limit ${MAX_INPUT_BYTES}`);
  }
  const sha256 = createHash('sha256').update(stream).digest('hex');
  const expectedOut = Buffer.concat([Buffer.from([0x01]), selected.artifact]);
  if (expectedOut.length === 0 || expectedOut.length > MAX_OUTPUT_BYTES) {
    throw new Error(`expected output ${expectedOut.length} exceeds limit ${MAX_OUTPUT_BYTES}`);
  }
  const expectedOutSha = createHash('sha256').update(expectedOut).digest('hex');

  return {
    stream,
    meta: {
      id: opts.id,
      input_sha256: sha256,
      input_bytes: stream.length,
      entry_count: opts.entries,
      evidence_count: opts.evidence,
      law_count: opts.laws,
      match_entry_index: opts.matchEntryIndex,
      match_evidence_index: opts.matchEvidenceIndex,
      expected_output_sha256: expectedOutSha,
      expected_output_bytes: expectedOut.length,
    },
  };
}

const opts = parseArgs(process.argv.slice(2));
const { stream, meta } = buildWorkload(opts);
mkdirSync(dirname(opts.out), { recursive: true });
writeFileSync(opts.out, stream);
if (opts.metaOut) {
  mkdirSync(dirname(opts.metaOut), { recursive: true });
  writeFileSync(opts.metaOut, `${JSON.stringify(meta, null, 2)}\n`);
} else {
  process.stdout.write(`${JSON.stringify(meta, null, 2)}\n`);
}
