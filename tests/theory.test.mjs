import assert from "node:assert/strict";
import { test } from "node:test";
import { open } from "../framework/host/engine.mjs";
import { verify } from "../framework/host/admit.mjs";
import { text } from "../framework/host/package.mjs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { existsSync, mkdtempSync } from "node:fs";

test("a requested point and wire guide instantiation but do not become facts", () => {
  const folder = "examples/bounds/library";
  verify(folder);
  const theory = open({ extra: [folder] });
  const ask = JSON.parse(text("examples/bounds/question.json"));
  const result = theory.derive(ask);
  assert.deepEqual(result.goals.map((g) => g.established), [true, false, false]);
  assert.ok(!result.goals[2].refuted);
  const negative = "examples/bounds/exclusions";
  verify(negative, [folder]);
  const extended = open({ extra: [folder, negative] });
  const answers = extended.derive(ask);
  assert.deepEqual(answers.goals.map((g) => [g.established, g.refuted]), [
    [true, false], [false, false], [false, true],
  ]);
  assert.equal(answers.goals[2].denials[0].rule, "ZeroCapacity");
  assert.equal(extended.derive({ ...ask, rounds: 0 }).goals[2].refuted, false);
  assert.equal(result.finite, false);
  assert.deepEqual(result.given, []);
  assert.equal(result.goals[1].reasons[0].guard, false);
  assert.equal(theory.derive({ ...ask, rounds: 0 }).goals[0].established, false);
});

test("derive joint consequences without conferring an input assumption", () => {
  const theory = open({ extra: ["examples/knowledge/library"] });
  const input = JSON.parse(text("examples/knowledge/hypotheses.json"));
  const dir = join(mkdtempSync(join(tmpdir(), "derive-")), "export");
  const result = theory.derive(input, dir);
  assert.ok(existsSync(join(dir, "src/evolve/specs/Question.antt")));
  assert.deepEqual(result.given, input.given);
  assert.deepEqual(
    result.goals.map((goal) => goal.established),
    [true, false],
  );
  assert.equal(result.goals[0].reasons.filter((r) => !r.missing.length).length, 2);
  assert.equal(theory.derive({ ...input, given: [] }).goals[0].established, false);
  assert.throws(
    () => theory.build({ ...input, nodes: [["Postings", [], [1, 0]]] }),
    /Unknown field given/,
  );
});

test("ordinary admission publishes a new predicate of other laws", () => {
  const path = "examples/property/library";
  const receipt = verify(path);
  const engine = open({ extra: [path] });
  const question = JSON.parse(text("examples/property/question.json"));
  assert.equal(receipt.state.version, engine.state.version);
  const res = engine.derive(question);
  assert.deepEqual(
    res.goals.map((g) => g.established),
    [true, true, false],
  );
  assert.ok(res.evidence.some((e) => e.rule === "Sensitive"));
  assert.equal(
    engine.query({ nodes: [["Concatenate", [], [1, 0, 0]]], ...question }).alternatives[0].goals[0]
      .established,
    true,
  );
  question.goals[0][1][0].key = "Absent";
  assert.throws(() => engine.derive(question), /Unknown reference/);
  const invalid = ["Sensitive", [{ key: "Sensitive" }], []];
  assert.throws(() => engine.derive({ goals: [invalid] }), /Session.antt:.*(?:Mismatch|refl|Path)/);
  assert.throws(() => engine.derive({ given: [invalid] }), /Question.antt:.*(?:Mismatch|refl|Path)/);
  assert.throws(() => engine.derive({ given: [["Postings", [], []]] }), /Question.antt:.*(?:Mismatch|refl|Path)/);
  assert.throws(() => engine.derive({ given: [["Postings", [2], [1, 0]]] }), /Question.antt:.*(?:Mismatch|refl|Path)/);
});
