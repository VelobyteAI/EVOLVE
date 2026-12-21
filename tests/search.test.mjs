import assert from "node:assert/strict";
import { test } from "node:test";
import { spawnSync } from "node:child_process";
import { open } from "../framework/host/engine.mjs";
import { explore } from "../framework/host/explore.mjs";
import { text } from "../framework/host/package.mjs";

const fixture = (name) => JSON.parse(text("examples/letters/" + name + ".json"));
const lib = open({ extra: ["base", "library", "knowledge"].map((d) => "examples/letters/" + d) });

test("partial selection, exact joint choices and undo preserve all correlations", () => {
  const { nodes, steps } = fixture("combined");
  const root = explore(lib, { nodes });
  const first = root.select(steps[0]);
  const next = first.patterns().paths[0].find((p) => p.rule === "Tune");
  assert.deepEqual(next.open, [0]);
  assert.deepEqual(next.at, [2]);
  const x = ["arg", 1, 0];
  const y = ["arg", 2, 0];
  const space = first.select(...steps.slice(1)).restrict(["<=", ["*", x, y], 32]);
  const wide = space.restrict(["<=", 16, x]);
  const together = wide.restrict(["<=", 2, y]);
  const pairs = (cursor) => cursor.query().alternatives.map((p) => p.steps.flatMap((s) => s.params));
  assert.deepEqual(pairs(together), [[16, 2]]);
  assert.deepEqual(pairs(together.undo()), [[16, 1], [16, 2], [32, 1]]);
  assert.deepEqual(pairs(space), [[8, 1], [8, 2], [8, 4], [16, 1], [16, 2], [32, 1]]);
  const empty = together.lock(1, 0, 8);
  assert.deepEqual(pairs(empty), []);
  assert.throws(() => empty.lock(1, 0, 16), /Conflicting/);
  assert.deepEqual(pairs(space.restrict(["not", ["=", ["arg", 3, 0], 7]])), []);
  const exact = together.at([[], [16], [2]]);
  const record = exact.build();
  assert.deepEqual(record.receipt.key.plan.schedule, lib.plan(exact.pin()).schedule);
  assert.equal(spawnSync(lib.authorize(record), [], { input: "!" }).stdout.toString(), "AB!");
  assert.ok(first.changes().paths.added.length);
  assert.deepEqual(root.input(), { nodes });
});

test("denied and hypothetical work cannot authorize a launch", () => {
  const input = fixture("default");
  const page = lib.possible(input);
  assert.equal(page.scope, "hypothetical-all-grants");
  assert.ok(page.alternatives[0].options.some((o) => o.runnable));
  assert.equal(lib.diagnose({ ...input, depth: 0 }).status, "depth-limit");
  const result = lib.diagnose(input);
  assert.equal(result.status, "unresolved");
  assert.equal(result.completeDepth, true);
  assert.equal(result.exhausted, true);
  assert.deepEqual(Array.from(lib.deepen({ ...input, depth: 0 }), (level) => level.result.status),
    ["depth-limit", "unresolved"]);
  const empty = lib.diagnose({ ...input, steps: [{ rule: "Fallback" }], depth: 0 });
  assert.equal(empty.exhausted, true);
  assert.equal(empty.query.blocked[0].options[0].granted, false);
  const early = lib.diagnose({ ...fixture("combined"), rounds: 0 });
  assert.equal(early.status, "proof-limit");
  assert.equal(early.exhausted, false);
  const recovered = Array.from(lib.deepen({ ...fixture("combined"), rounds: 0 }));
  assert.equal(recovered.at(0).result.status, "proof-limit");
  assert.equal(recovered.at(-1).result.status, "complete");
  assert.ok(recovered.at(-1).pinned.rounds > 0);
  assert.deepEqual(lib.plan(recovered.at(-1).pinned), recovered.at(-1).result.result);
  assert.ok(result.frontier[0].partial.pending.length);
  assert.throws(() => lib.build(input), /No runnable/);
  assert.throws(() => lib.authorize(page), /Stale/);
  assert.equal(lib.diagnose({ nodes: [["Frame", [], [1, 0]]] }).status, "complete");
});

test("sufficiency exposes the common witness even before it is bound", () => {
  const goal = ["Present", [], [7]];
  const before = lib.derive({ goals: [goal] }).goals[0];
  assert.equal(before.established, false);
  const reason = before.sufficient.find((s) => s.rule === "Recognize");
  assert.deepEqual(reason.open, [0]);
  assert.deepEqual(reason.links, [[1, 7]]);
  assert.deepEqual(reason.needs, [["Block", [[0]], [1, 0]]]);
  assert.equal(reason.before.length, 2);
  const after = lib.derive({ goals: [goal], given: [["Block", [8], [7, 0]]] });
  assert.equal(after.goals[0].established, true);
  assert.ok(after.known.some(([key]) => key === "Marked"));
  assert.equal(lib.derive({ goals: [goal] }).goals[0].established, false);
});
