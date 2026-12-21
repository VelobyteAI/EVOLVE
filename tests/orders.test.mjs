import assert from "node:assert/strict";
import { test } from "node:test";
import { open } from "../framework/host/engine.mjs";
import { explore } from "../framework/host/explore.mjs";
import { text } from "../framework/host/package.mjs";

test("call orders are legal choices and the boundary can require a noncanonical one", () => {
  const request = JSON.parse(text("examples/order/program.json"));
  const extra = ["examples/letters/base"];
  const arbitrary = open({ extra });
  const left = [2, 3, 1], right = [3, 2, 1];
  const branch = explore(arbitrary, request);
  assert.deepEqual(branch.orders().paths[0].alternatives.map((s) => s.order), [left, right]);
  assert.deepEqual(branch.plan().order, left);
  assert.deepEqual(branch.order(right).plan().order, right);
  assert.deepEqual(branch.order(right).undo().plan().order, left);
  for (const invalid of [[1, 2, 3], [2, 2, 1], [2, 3], [0, 2, 3, 1]]) {
    assert.throws(() => branch.order(invalid).plan(), /No runnable/);
  }
  const required = open({ extra, boundary: "examples/order/RightFirst.antt" });
  const p = explore(required, request);
  assert.deepEqual(p.orders().paths[0].alternatives.map((s) => s.permitted), [false, true]);
  assert.deepEqual(p.plan().order, right);
  assert.throws(() => p.order(left).plan(), /No runnable/);
  const pinned = p.pin();
  assert.deepEqual(pinned.order, right);
  assert.deepEqual(arbitrary.plan(pinned).order, right);
  const program = required.build(pinned);
  assert.deepEqual(program.receipt.key.plan.schedule.map((a) => a[0]), ["Frame", "Mark", "Concatenate"]);
  const run = required.run(program, { input: "?" });
  assert.equal(run.status, 0);
  assert.equal(run.stdout.toString(), "B?A?");
});
