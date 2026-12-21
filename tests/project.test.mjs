import assert from "node:assert/strict";
import { test } from "node:test";
import { join } from "node:path";
import { appendFileSync } from "node:fs";
import { temporary } from "../framework/host/artifacts.mjs";
import { open } from "../framework/host/engine.mjs";
import { explore } from "../framework/host/explore.mjs";
import { invoke, text } from "../framework/host/package.mjs";

const root = JSON.parse(text("examples/families/problem.json"));
const engine = open({ extra: ["examples/families/library"] });

test("caller settings have a joint domain before any rewrite, and pins survive a later alternative", () => {
  const branch = explore(engine, root);
  const all = branch.configurations();
  assert.equal(all.closed, true);
  assert.equal(all.points.length, 9);
  assert.deepEqual(all.points.filter((p) => p.choice).map((p) => p.values), [
    [8, 1], [8, 2], [8, 4], [16, 1], [16, 2], [32, 1],
  ]);
  const restricted = branch.restrict(["<=", 16, ["setting", 0]], ["<=", 2, ["setting", 1]]);
  assert.deepEqual(restricted.plan().settings, [16, 2]);
  assert.deepEqual(restricted.undo().plan().settings, [8, 1]);
  const locked = restricted.set(0, 8);
  assert.throws(() => locked.plan(), /No runnable/);
  assert.throws(() => locked.set(0, 16), /Conflicting/);
  const conflict = branch.set(1, 7).diagnose();
  assert.equal(conflict.status, "settings-conflict");
  assert.equal(conflict.exhausted, true);
  const pin = restricted.pin();
  assert.deepEqual(pin.fixed, { 0: 16, 1: 2 });
  const program = engine.build(pin);
  assert.deepEqual(program.receipt.key.plan.schedule, [["ScaledTag", [16, 2], [1, 0]]]);
  assert.deepEqual(engine.run(program, { input: "z" }).stdout, Buffer.from([32, 122]));
});

test("an open caller value can control a subsequent rewrite without enumerating the family", () => {
  const open = {
    settings: [{ default: 0 }],
    nodes: [["Tag", [["setting", 0]], [1, 0]]],
    steps: [{ rule: "Scale", lock: { 2: 1 } }],
    constraints: [["=", ["arg", 0, 1], ["setting", 0]]],
  };
  const first = explore(engine, open);
  assert.equal(first.configurations().closed, false);
  const chosen = first.set(0, "18446744073709551614");
  assert.equal(chosen.configurations().closed, true);
  assert.deepEqual(chosen.plan().schedule, [
    ["ScaledTag", ["18446744073709551614", 1], [1, 0]],
  ]);
  assert.throws(() => chosen.lock(0, 1, 2).plan(), /No runnable/);
  assert.equal(first.restrict(["<", 0, ["setting", 0]]).diagnose().exhausted, false);
  temporary((dir) => {
    const dest = join(dir, "checked");
    engine.space(open, dest);
    appendFileSync(join(dest, "src/evolve/specs/Space.antt"), `
pub distant : linkableAt [ 55555555 ] [ [ 55555555, 55555555, 1 ] ] ≡ true
distant = refl

pub mismatch : allowedAt [ 55555555 ] [ [ 55555555, 55555811, 1 ] ] ≡ false
mismatch = refl
`);
    invoke(process.env.ANTT, ["check", "-j", "4", "src"], dest);
  });
});

test("a dead first root cannot strand an available alternative", () => {
  const search = open({ extra: ["tests/fixtures/depth"] });
  const request = { settings: [{ choices: [9, 0] }], nodes: [["Stage", [["setting", 0]], [1, 0]]] };
  const limited = search.diagnose({ ...request, depth: 1 });
  assert.equal(limited.status, "depth-limit");
  assert.deepEqual(limited.cases.map((c) => c.status), ["unresolved", "depth-limit"]);
  assert.deepEqual(search.plan(request).settings, [0]);
});

test("an external client can decide exact points in a sixty-dimensional space", () => {
  const input = {
    settings: Array.from({ length: 60 }, () => ({ choices: [0, 1] })),
    nodes: [["Postings", [], [1, 0]]],
    constraints: [["=", ["setting", 0], ["setting", 59]]],
  };
  temporary((dir) => {
    const dest = join(dir, "checked");
    engine.space(input, dest);
    const path = join(dest, "src/evolve/specs/Space.antt");
    const vector = Array(60).fill(1);
    appendFileSync(path, `
pub distant : linkableAt [ ${vector.join(", ")} ] [] ≡ true
distant = refl
`);
    vector[0] = 0;
    appendFileSync(path, `
pub adjacent : linkableAt [ ${vector.join(", ")} ] [] ≡ false
adjacent = refl
`);
    invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], dest);
    const fixed = Object.fromEntries(vector.entries());
    assert.throws(() => engine.plan({ ...input, fixed }), /No runnable/);
    fixed[0] = 1;
    assert.deepEqual(engine.plan({ ...input, fixed }).settings, Array(60).fill(1));
  });
});
