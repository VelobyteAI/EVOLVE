import assert from "node:assert/strict";
import { test } from "node:test";
import { open, pin } from "../framework/host/engine.mjs";
import { verify } from "../framework/host/admit.mjs";
import { text } from "../framework/host/package.mjs";

test("a new caller obtains its first implementation using a pre-existing theorem", () => {
  const project = "examples/buckets/project";
  const provider = "examples/buckets/provider";
  const facts = "examples/bounds/library";
  const input = JSON.parse(text("examples/buckets/program.json"));
  verify(project);
  verify(provider, [project, facts]);
  const missing = open({ extra: [project, facts] });
  assert.equal(missing.diagnose(input).status, "unresolved");
  const current = open({ extra: [project, facts, provider] });
  const decision = current.plan(input);
  assert.deepEqual(decision.schedule, [["Residue", [31], [1, 0]]]);
  assert.deepEqual(decision.inputEvidence, [{ rule: "Capacity", params: [31, 256], links: [[0, 0]] }]);
  const record = current.build(pin(input, decision));
  for (const size of [0, 1, 30, 31, 32, 255, 1037]) {
    const out = current.run(record, { input: Buffer.alloc(size, 9) });
    assert.equal(out.status, 0);
    assert.deepEqual(out.stdout, Buffer.from([size % 31]));
  }
  const unsafe = { nodes: [["Residue", [300], [1, 0]]] };
  const refusal = current.diagnose(unsafe);
  assert.equal(refusal.completeDepth, true);
  assert.equal(refusal.exhausted, false);
  assert.deepEqual(refusal.frontier[0].partial.unmet, [["Slot", [300, 256], [0]]]);
  assert.throws(() => current.build(unsafe), /No runnable/);
  assert.throws(() => current.build({ ...input, rounds: 0 }), /No runnable/);
  assert.equal(current.diagnose({ ...input, rounds: 0 }).status, "proof-limit");
  const hypothetical = current.derive({ goals: [["Slot", [300, 256], [0]]] });
  assert.equal(hypothetical.goals[0].established, false);
});
