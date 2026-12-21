import assert from "node:assert/strict";
import { test } from "node:test";
import { temporary } from "../framework/host/artifacts.mjs";
import { collect, invoke, text, workspace } from "../framework/host/package.mjs";
import { certifyPlan, choose } from "../framework/host/report.mjs";
import { session } from "../framework/host/session.mjs";

test("the recorded derivation, visible rights and choices must match even for the same schedule", () => {
  const source = "examples/letters/";
  const roots = ["base", "library", "knowledge", "fusion"].map((d) => source + d);
  const library = collect(["library", ...roots]);
  const request = JSON.parse(text(source + "cross.json"));
  function validate(edit) {
    temporary((dir) => {
      const work = workspace(dir, library);
      session(work, request, [61]);
      const plan = choose(work);
      const original = structuredClone(plan.schedule);
      edit?.(plan);
      assert.deepEqual(plan.schedule, original);
      certifyPlan(work, plan);
      invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], work.root);
    });
  }
  validate();
  for (const edit of [
    (p) => p.steps.at(-1).evidence.pop(),
    (p) => p.steps[0].at.push(5),
    (p) => p.steps[1].params[0] = 16,
    (p) => p.rights.pop(),
    (p) => p.steps.at(-1).evidence.at(-1).witnesses[0]++,
  ]) assert.throws(() => validate(edit), /Answer.antt:.*(?:Mismatch|refl|Path)/);
});
