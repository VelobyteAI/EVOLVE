#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const MAX_INPUT_BYTES = 16 * 1024 * 1024;
const MAX_START = 65_535;

function varint(n) {
  if (!Number.isInteger(n) || n < 0) {
    throw new Error(`invalid varint value: ${n}`);
  }
  const out = [];
  let v = n;
  while (true) {
    const b = v & 0x7f;
    v = Math.floor(v / 128);
    if (v === 0) {
      out.push(b);
      return Buffer.from(out);
    }
    out.push(b | 0x80);
  }
}

function encBytes(buf) {
  return Buffer.concat([varint(buf.length), buf]);
}

function encKeyList(items) {
  return Buffer.concat([varint(items.length), ...items.map(encBytes)]);
}

function encArchive(items) {
  return Buffer.concat([Buffer.from([0x41]), encKeyList(items)]);
}

function encOffer(base, member) {
  return Buffer.concat([Buffer.from([0x43]), encKeyList(base), encBytes(member)]);
}

function directMember(target) {
  return Buffer.concat([Buffer.from([0x01]), encBytes(target)]);
}

function conditionalMember(target, prodMember, prodParam, outPort, inPort, stmt, gen) {
  return Buffer.concat([
    Buffer.from([0x02]),
    encBytes(target),
    encBytes(prodMember),
    encBytes(prodParam),
    encBytes(outPort),
    encBytes(inPort),
    encBytes(stmt),
    encBytes(gen),
  ]);
}

function uintLe(value, width) {
  const buf = Buffer.alloc(width);
  let v = value;
  for (let i = 0; i < width; i += 1) {
    buf[i] = v & 0xff;
    v = Math.floor(v / 256);
  }
  return buf;
}

function parseArgs(argv) {
  const opts = {
    out: null,
    metaOut: null,
    members: 20_000,
    requests: 160,
    start: 5,
    matchIndex: 10_000,
    payloadBytes: 2,
    id: 'stream-lookup-conditional-v1',
  };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    const v = argv[i + 1];
    if (k === '--out') { opts.out = v; i += 1; }
    else if (k === '--meta-out') { opts.metaOut = v; i += 1; }
    else if (k === '--members') { opts.members = Number(v); i += 1; }
    else if (k === '--requests') { opts.requests = Number(v); i += 1; }
    else if (k === '--start') { opts.start = Number(v); i += 1; }
    else if (k === '--match-index') { opts.matchIndex = Number(v); i += 1; }
    else if (k === '--payload-bytes') { opts.payloadBytes = Number(v); i += 1; }
    else if (k === '--id') { opts.id = v; i += 1; }
    else { throw new Error(`unknown argument: ${k}`); }
  }
  if (!opts.out) throw new Error('--out is required');
  if (!Number.isInteger(opts.members) || opts.members < 1) throw new Error('invalid --members');
  if (!Number.isInteger(opts.requests) || opts.requests < 1) throw new Error('invalid --requests');
  if (!Number.isInteger(opts.start) || opts.start < 0 || opts.start > MAX_START) {
    throw new Error(`--start must be in 0..${MAX_START}`);
  }
  if (!Number.isInteger(opts.matchIndex) || opts.matchIndex < -1 || opts.matchIndex >= opts.members) {
    throw new Error('invalid --match-index');
  }
  if (!Number.isInteger(opts.payloadBytes) || opts.payloadBytes < 1 || opts.payloadBytes > 8) {
    throw new Error('invalid --payload-bytes');
  }
  if (256 ** opts.payloadBytes < opts.members) {
    throw new Error('--payload-bytes too small for unique --members');
  }
  return opts;
}

function buildWorkload(opts) {
  const producer = directMember(Buffer.from('producer-0', 'ascii'));
  const prodParam = varint(0);
  const outPort = Buffer.from('out', 'ascii');
  const inPort = Buffer.from('in', 'ascii');
  const stmt = Buffer.from('premise-ok', 'ascii');
  const gen = Buffer.from('gen-1', 'ascii');
  const startParam = varint(opts.start);

  const archiveMembers = new Array(opts.members);
  for (let i = 0; i < opts.members; i += 1) {
    archiveMembers[i] = directMember(uintLe(i, opts.payloadBytes));
  }
  const target = opts.matchIndex >= 0
    ? archiveMembers[opts.matchIndex]
    : directMember(Buffer.from('absent-target', 'ascii'));

  const conditional = conditionalMember(
    target,
    producer,
    prodParam,
    outPort,
    inPort,
    stmt,
    gen,
  );
  const maxStart = Math.max(opts.start, 8);
  const fact = Buffer.concat([
    encBytes(producer),
    encBytes(prodParam),
    encBytes(outPort),
    encBytes(conditional),
    encBytes(startParam),
    encBytes(inPort),
    encBytes(stmt),
    encBytes(gen),
  ]);
  const seal = Buffer.concat([encBytes(conditional), encBytes(startParam)]);
  const env = Buffer.concat([
    Buffer.from([0x45]),
    varint(maxStart),
    varint(1),
    fact,
    varint(1),
    seal,
  ]);
  const query = Buffer.concat([Buffer.from([0x51, 0x01]), encBytes(env)]);
  const largeArchive = encArchive(archiveMembers);

  const prefix = Buffer.concat([
    Buffer.from([0x52, 0x54, 0x4c, 0x45, 0x01]),
    Buffer.from([0x01, 0x01]),
    encBytes(encArchive([])),
    Buffer.from([0x02]),
    encBytes(encOffer([], producer)),
    Buffer.from([0x02]),
    encBytes(encOffer([producer], conditional)),
    Buffer.from([0x04]),
    encBytes(query),
    Buffer.from([0x05, 0x01]),
  ]);
  const bindCmd = Buffer.concat([
    Buffer.from([0x06, 0x00]),
    encBytes(env),
    Buffer.from([0x01]),
    encBytes(largeArchive),
  ]);
  const totalBytes = prefix.length + bindCmd.length * opts.requests;
  if (totalBytes > MAX_INPUT_BYTES) {
    throw new Error(`generated stream ${totalBytes} exceeds limit ${MAX_INPUT_BYTES}`);
  }
  const chunks = [prefix];
  for (let i = 0; i < opts.requests; i += 1) {
    chunks.push(bindCmd);
  }
  const stream = Buffer.concat(chunks);
  const sha256 = createHash('sha256').update(stream).digest('hex');
  return {
    stream,
    meta: {
      id: opts.id,
      input_sha256: sha256,
      input_bytes: stream.length,
      archive_members: opts.members,
      archive_bytes: largeArchive.length,
      bind_exec_requests: opts.requests,
      start_pos: opts.start,
      match_index: opts.matchIndex,
      payload_bytes: opts.payloadBytes,
      conditional_premise: true,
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
