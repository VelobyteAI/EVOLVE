import { test } from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { cpSync, mkdtempSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { open, pin } from "../framework/host/engine.mjs";
import { deployment } from "../framework/host/live.mjs";
import { pack, restore } from "../framework/host/bundle.mjs";
import { text } from "../framework/host/package.mjs";
import { linkClient } from "../framework/host/client.mjs";

const scratch = mkdtempSync(join(tmpdir(), "replacement-"));
const extra = ["examples/contribution/library"];
const root = JSON.parse(text("examples/index.json"));
const steps = JSON.parse(text("examples/contribution/steps.json"));
const authority = join(scratch, "rights");
writeFileSync(authority, "[]");
const original = open({ authority });
const extended = open({ authority, extra });

test("a selected library worker observes the operator's grant and its withdrawal", () => {
  const source = join(scratch, "restricted");
  cpSync("examples/contribution/library", source, { recursive: true });
  const rule = join(source, "Factor/rule.antt");
  writeFileSync(rule, text(rule).replace("fresh = [ 2 ]", "fresh = [ 2 ]; rights = [ 11 ]"));
  const grants = join(scratch, "index-authority");
  writeFileSync(grants, "[]");
  const config = { extra: [source], authority: grants, index: [{ rule: "Factor" }] };
  assert.throws(() => open(config), /No runnable/);
  writeFileSync(grants, "[11]");
  const selected = open(config);
  assert.deepEqual(selected.state.indexRights, [11]);
  assert.deepEqual(selected.index.receipt.key.grants, [11]);
  const record = selected.build(root);
  assert.deepEqual(selected.run(record, { input: Buffer.from([1, 1, 0]) }).stdout, Buffer.from([1, 1]));
  writeFileSync(grants, "[]");
  config.index.pop();
  assert.throws(() => selected.query(root), /grants changed/);
  assert.throws(() => selected.run(record), /grants changed/);
  config.index.push({ rule: "Factor" });
  assert.throws(() => open(config), /No runnable/);
  assert.equal(open({ ...config, index: [] }).plan(root).runnable, true);
});
const input = Buffer.from([1, 2, 0, 1]);
const expected = Buffer.from([0, 1, 1]);

test("drive commits accepted transitions in order and stops on rejection", () => {
  const lib = open({ extra: ["examples/letters/base", "examples/letters/library"] });
  const request = JSON.parse(text("examples/history/program.json"));
  const program = lib.build(request);
  const linked = linkClient(lib, program, "examples/history", join(scratch, "history"));
  assert.deepEqual(program.receipt.key.plan.schedule, [["Compact", [2], [1, 0]]]);
  for (const initial of [Buffer.alloc(0), Buffer.from([0, 255, 66])]) {
    const result = linked.run({ input: initial });
    assert.equal(result.status, 0);
    assert.deepEqual(result.stdout, Buffer.concat([Buffer.from([65, 66, 2, 65, 66, 1]), initial, Buffer.from([2])]));
  }
});

test("staged activation, deferred work and rollback", async () => {
  const operator = deployment(original, root);
  const defaultProgram = operator.prepare([]);
  const newProgram = operator.prepare(steps, "", extended);
  const checked = extended.build({ ...root, steps }, "", undefined, original);
  assert.equal(checked.receipt.key.previous, original.state.version);
  assert.match(text(join(checked.path, "evolve/specs/Run.antt")), /pub previousExports/);
  assert.throws(() => original.build(root, "", undefined, extended), /Caller installation changed/);
  assert.notEqual(defaultProgram.image, newProgram.image);
  assert.throws(() => operator.acquire(null), /No active/);
  operator.activate(defaultProgram, 0);
  const old = operator.acquire({ counter: 19 });
  const continuation = old.retain();
  const child = old.start();
  const bytes = [];
  child.stdout.on("data", (b) => bytes.push(b));
  const closed = once(child, "close");
  child.stdin.write(input);
  operator.activate(newProgram, 1);
  assert.throws(() => operator.activate(defaultProgram, 1), /generation/);
  old.release();
  assert.equal(continuation.state.counter, 19);
  assert.equal(continuation.token, defaultProgram);
  const next = operator.acquire({ counter: 0 });
  assert.equal(next.token, newProgram);
  assert.equal(continuation.outstanding(), 2);
  child.stdin.end();
  assert.equal((await closed)[0], 0);
  assert.deepEqual(Buffer.concat(bytes), expected);
  assert.equal(continuation.outstanding(), 1);
  continuation.release();
  assert.equal(continuation.outstanding(), 0);
  assert.throws(() => continuation.start(), /released/);
  next.release();
  assert.equal(operator.activate(defaultProgram, 2), 3);
  writeFileSync(authority, "[11]");
  try {
    assert.throws(() => operator.acquire(null), /grants changed/);
  } finally {
    writeFileSync(authority, "[]");
  }
});

test("in-place publication preserves mounted work and live grant checks", async () => {
  const path = join(scratch, "published");
  cpSync("library", path, { recursive: true });
  const prior = open({ base: path, authority });
  const events = [];
  const operator = deployment(prior, root, { observe: (event) => events.push(event) });
  const first = operator.prepare([]);
  operator.activate(first, 0);
  const deferred = operator.acquire({ privateState: "preserve" });
  cpSync(extra[0], path, { recursive: true });
  assert.throws(() => prior.plan(root), /Library changed/);
  const second = operator.prepare(steps, "", open({ base: path, authority }));
  assert.equal(operator.diagnostics().active, first.id);
  operator.activate(second, 1);
  assert.throws(() => operator.retire(first), /Outstanding/);
  writeFileSync(authority, "[1]");
  try {
    assert.throws(() => deferred.start(), /grants changed/);
  } finally {
    writeFileSync(authority, "[]");
  }
  const child = deferred.start();
  const closed = once(child, "close");
  const bytes = [];
  child.stdout.on("data", (b) => bytes.push(b));
  deferred.release();
  assert.throws(() => operator.retire(first), /Outstanding/);
  child.stdin.end(input);
  assert.equal((await closed)[0], 0);
  assert.deepEqual(Buffer.concat(bytes), expected);
  operator.retire(first);
  assert.throws(() => operator.activate(first, 2), /another caller/);
  assert.throws(() => operator.retire(second), /active/);
  await new Promise((done) => setImmediate(done));
  assert.deepEqual(events.filter((e) => e.request).map((e) => [e.type, e.generation, e.id]), [
    ["started", 1, first.id], ["finished", 1, first.id],
  ]);
  assert.ok(!JSON.stringify(events).includes("privateState"));
  assert.deepEqual(operator.diagnostics(), {
    started: 1, finished: 1, failed: 0, holders: 0, observerErrors: 0, generation: 2, active: second.id,
  });
  const record = extended.build(root);
  const run = extended.run(record, { input });
  assert.equal(run.status, 0);
  assert.deepEqual(run.stdout, expected);
});

test("an independent Rattle application calls the selected theorem twice", () => {
  const program = original.build(JSON.parse(text("examples/concatenate.json")));
  const linked = linkClient(original, program, "examples/client", join(scratch, "twice"));
  assert.equal(linked.component, program.receipt.image);
  assert.notEqual(linked.image, linked.component);
  const result = linked.run({ input });
  assert.equal(result.status, 0);
  assert.deepEqual(result.stdout, Buffer.concat(Array(9).fill(input)));
  writeFileSync(authority, "[5]");
  try {
    assert.throws(() => linked.run({ input }), /grants changed/);
  } finally {
    writeFileSync(authority, "[]");
  }
  writeFileSync(join(scratch, "twice", "receipt.json"), "{}");
  assert.throws(() => linked.run({ input }), /Linked evidence/);
});

test("a Rattle consumer proves the order and identity of repeated intermediate observations", () => {
  const caller = open({ extra: ["examples/letters/base"] });
  const program = caller.build(JSON.parse(text("examples/export/program.json")));
  const linked = linkClient(caller, program, "examples/export", join(scratch, "exports"));
  for (const bytes of ["", "HELLO"]) {
    const result = linked.run({ input: bytes });
    assert.equal(result.status, 0);
    assert.equal(result.stdout.toString(), "B" + bytes + "AB" + bytes + "B" + bytes);
  }
});

test("pin the actual bindings and reopen with fresh authority", () => {
  const config = { ...root, steps };
  const selected = pin(config, extended.plan(config));
  const record = extended.build(selected);
  assert.throws(() => original.authorize(record), /Stale/);
  assert.throws(() => extended.authorize(structuredClone(record)), /Stale/);
  const changed = structuredClone(selected);
  changed.steps[0].bind[1] = 2;
  assert.throws(() => extended.plan(changed), /No runnable/);
  const dir = join(scratch, "saved");
  const bundle = pack(extended, record, dir);
  const after = join(scratch, "growing");
  cpSync("framework", join(after, "framework"), { recursive: true });
  cpSync("library", join(after, "library"), { recursive: true });
  cpSync("examples/knowledge/library", join(after, "library"), { recursive: true });
  const prior = process.cwd();
  let restored;
  try {
    process.chdir(after);
    writeFileSync(authority, "[7]");
    restored = restore(dir, bundle.digest, authority);
    assert.deepEqual(restored.receipt.key.grants, [7]);
  } finally {
    process.chdir(prior);
    writeFileSync(authority, "[]");
  }
  assert.equal(restored.receipt.image, record.receipt.image);
  assert.deepEqual(spawnSync(join(restored.path, "program"), [], { input }).stdout, expected);
  writeFileSync(join(dir, "manifest.json"), "{}");
  assert.throws(() => restore(dir, bundle.digest, authority), /digest mismatch/);
});
