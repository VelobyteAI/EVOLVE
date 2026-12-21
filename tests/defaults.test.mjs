import assert from "node:assert/strict";
import { test } from "node:test";
import { open, pin } from "../framework/host/engine.mjs";

test("a cycle before an eight-step default cannot strand the program", () => {
  const lib = open({ extra: ["tests/fixtures/depth"] });
  const input = { nodes: [["Stage", [0], [1, 0]]] };
  assert.equal(lib.diagnose({ ...input, depth: 1 }).status, "depth-limit");
  const answer = lib.plan(input);
  assert.deepEqual(answer.steps.map((s) => s.rule), [...Array(7).fill("Next"), "Finish"]);
  const picked = pin(input, answer);
  assert.deepEqual(lib.plan(picked), answer);
  const record = lib.build(input);
  const result = lib.run(record, { input: Buffer.from([4, 4, 0, 3]) });
  assert.deepEqual(result.stdout, Buffer.from([1, 1, 0]));
});
