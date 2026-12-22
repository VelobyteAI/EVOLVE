import assert from "node:assert/strict";
import { test } from "node:test";
import { open } from "../framework/host/engine.mjs";
import { verify } from "../framework/host/admit.mjs";
import { invoke, text } from "../framework/host/package.mjs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { appendFileSync, existsSync, mkdtempSync, writeFileSync } from "node:fs";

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
  const inverted = ask.goals.map(([key, args, ports]) => ["!", [{ key }, ...args], ports]);
  const negativeAnswers = extended.derive({ goals: inverted });
  assert.deepEqual(negativeAnswers.goals.map((g) => [g.established, g.refuted]), [
    [false, true], [false, false], [true, false],
  ]);
  assert.equal(negativeAnswers.goals[0].counterproof[0].rule, "Capacity");
  assert.equal(negativeAnswers.goals[2].proof[0].rule, "ZeroCapacity");
  assert.equal(theory.derive({ given: [inverted[2]], goals: ask.goals }).goals[2].refuted, true);
  assert.equal(theory.derive(ask).goals[2].refuted, false);
  assert.throws(() => theory.query({ nodes: [], output: 0, given: [inverted[2]] }), /Unknown field/);
  assert.throws(() => theory.query({ nodes: [inverted[2]] }), /Unknown or malformed/);
  assert.equal(extended.derive({ ...ask, rounds: 0 }).goals[2].refuted, false);
  assert.equal(result.finite, false);
  assert.deepEqual(result.given, []);
  assert.equal(result.goals[1].reasons[0].guard, false);
  assert.equal(theory.derive({ ...ask, rounds: 0 }).goals[0].established, false);
  const anchored = (p) => theory.derive({ match: { rows: [["Slot", [31, p], [0]]], bind: { 0: 17 } } });
  const direct = anchored(33);
  assert.deepEqual(direct.matches[0].rows, [ask.goals[0]]);
  assert.equal(direct.providers[0].rule, "Capacity");
  const invalid = anchored(3);
  assert.deepEqual(invalid.matches, []);
  assert.equal(invalid.providers[0].guard, false);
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

test("a joint query discovers implementations under one common parameter and wire environment", () => {
  const engine = open({ extra: ["examples/knowledge/library"] });
  const input = JSON.parse(text("examples/knowledge/joint.json"));
  const proof = join(mkdtempSync(join(tmpdir(), "joint-")), "result");
  const result = engine.derive(input, proof);
  assert.match(text(join(proof, "src/evolve/specs/Question.antt")), /pub exact/);
  assert.deepEqual(result.matches.map((m) => m.rows[0]), input.given);
  for (const hit of result.matches) {
    assert.equal(hit.rows[0][2][0], hit.rows[1][2][0]);
    assert.deepEqual(hit.proof.map((step) => step.rule), ["FlagResult"]);
    assert.deepEqual(hit.rows[1], ["Flags", [], [Object.fromEntries(hit.wires)[1]]]);
  }
  const ask = (patch) => engine.derive({ ...input, match: { ...input.match, ...patch } }).matches;
  assert.deepEqual(ask({ bind: { 2: 9 } }).map((m) => m.rows[0]), [input.given[1]]);
  assert.deepEqual(ask({ bind: { 1: 11, 2: 9 } }), []);
  assert.deepEqual(ask({ lock: { 0: { key: "Concatenate" } } }), []);
  const page = engine.query({
    nodes: [["Concatenate", [], [1, 0, 0]]],
    match: { rows: [[[0], [], [1, 2, 2]], ["Associative", [[0]], []]] },
  }).alternatives[0];
  assert.deepEqual(page.matches.map((m) => m.rows[0][0]), ["Concatenate"]);
  assert.equal(page.matches[0].proof[0].rule, "ConcatenateLaw");
  assert.ok(engine.show("FlagResult").source.proof);
  assert.throws(() => engine.show("Absent"), /Unknown/);
});

test("growing the vocabulary preserves previous higher-order questions and reopens old generic rules", () => {
  const scope = "examples/classes/scope";
  const operations = "examples/classes/operations";
  const lemmas = "examples/classes/lemmas";
  const ask = JSON.parse(text("examples/classes/scope.json"));
  const evidence = join(mkdtempSync(join(tmpdir(), "admitted-")), "proof");
  const initial = verify(scope, [], evidence);
  assert.match(initial.proof, /^[0-9a-f]{64}$/);
  assert.equal(initial.theory.source, initial.proof);
  assert.match(text(join(evidence, "src/evolve/specs/Admission.antt")), /pub preserves/);
  invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], evidence);
  const prior = open({ extra: [scope] }).derive(ask);
  assert.deepEqual(prior.goals.map((g) => [g.established, g.refuted]), [[true, false], [false, true]]);
  const program = JSON.parse(text("examples/classes/program.json"));
  const base = [scope, operations];
  verify(operations, [scope]);
  const before = open({ extra: base });
  assert.throws(() => before.plan(program), /No runnable/);
  const demand = { match: { rows: [["EqualSize", [], [0, 1, 2]]], bind: { 0: 2, 1: 1, 2: 0 } } };
  const asked = before.derive(demand);
  assert.deepEqual(asked.matches, []);
  const choice = asked.providers.find((p) => p.rule === "Swap");
  assert.deepEqual(choice.needs[0], ["EqualSize", [], [2, 0, 1]]);
  assert.equal(choice.needs[1][0], "Commutative");
  assert.deepEqual(choice.missing, choice.needs);
  assert.deepEqual(before.derive(ask).goals, prior.goals);
  const checked = verify(lemmas, base);
  const after = open({ extra: [...base, lemmas] });
  const suggestion = after.derive(demand).providers.find((p) => p.rule === "Swap");
  assert.deepEqual(suggestion.missing, [choice.needs[0]]);
  assert.equal(checked.state.version, after.state.version);
  const dir = join(mkdtempSync(join(tmpdir(), "scope-")), "proof");
  assert.deepEqual(after.derive(ask, dir).goals, prior.goals);
  const root = join(dir, "src/evolve/specs");
  appendFileSync(join(root, "Lib.antt"), "pub mod Later\n");
  writeFileSync(join(root, "Later.antt"), `from Rattle.evolve.specs.Catalog use world
from Rattle.evolve.specs.Keys use HasMember, Commutative, BothEmpty
from Rattle.evolve.specs.ProofClassBothEmpty use sound
from std.List use [], ◌∷◌
from std.Path use refl

pub populated : world HasMember [ Commutative, BothEmpty ] []
populated = (refl, (BothEmpty, (sound [] (λ _. []) refl tt tt).1.0))
`);
  invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], dir);
  const actions = after.query({ nodes: program.nodes, ask: { rule: "Swap" } }).alternatives[0].options;
  assert.deepEqual(actions.filter((o) => o.selectable).map((o) => o.at), [[2], [3]]);
  const plan = after.plan(program);
  assert.equal(plan.steps[0].evidence[0].rule, "ClassEqualSize");
  const one = (key) => after.run(after.build({ nodes: [[key, [], [1, 0, 0]]] }), { input: "x" }).stdout;
  assert.deepEqual(one("EqualSize"), Buffer.from([1]));
  assert.deepEqual(one("BothEmpty"), Buffer.from([0]));
});
