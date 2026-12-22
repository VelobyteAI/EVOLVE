import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { appendFileSync, cpSync, writeFileSync } from "node:fs";
import { open, verify, linkClient } from "../framework/api.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { invoke, text } from "../framework/host/package.mjs";

test("an external caller proves ticket conservation, unique issuance and refusal on exhaustion", () => {
  temporary((folder) => {
    const previous = process.cwd();
    cpSync("examples/tickets", folder, { recursive: true });
    try {
      process.chdir(folder);
      exercise(join(previous, "examples/history"));
      assert.equal(process.cwd(), folder);
    } finally {
      process.chdir(previous);
    }
  });
});

function exercise(different) {
  const source = ".";
  const contribution = join(source, "library");
  const accepted = verify(contribution);
  const engine = open({ extra: [contribution] });
  assert.equal(accepted.state.version, engine.state.version);
  const request = JSON.parse(text(join(source, "program.json")));
  assert.deepEqual(engine.query({ ...request, requires: [] }).alternatives[0].unmet,
    [["Stocked", [], [0]], ["Stocked", [], [0]]]);
  const record = engine.build(request, "", source);
  temporary((dir) => {
    assert.throws(() => linkClient(engine, record, different, join(dir, "wrong")), /different caller/);
    const linked = linkClient(engine, record, source, join(dir, "installed"));
    assert.equal(linked.image, record.receipt.image);
    for (const values of [[], [9], [9, 7], [9, 7, 1], [9, 9, 7, 7], [0, 255, 11, 13, 27, 0]]) {
      const output = linked.run({ input: Buffer.from(values) });
      assert.equal(output.status, 0);
      assert.deepEqual(output.stdout, Buffer.from([...values.slice(3), values.length < 3 ? 2 : 0]));
    }
  });
  const changed = { ...request, observe: [1] };
  assert.equal(engine.query(changed).alternatives[0].runnable, true);
  assert.throws(() => engine.build(changed, "", source), /Ledger.antt/);
}

test("an independent theorem gives two shared local values without inventing executable wires", () => {
  const base = "examples/tickets/library";
  const addition = "examples/tickets/split";
  const q = JSON.parse(text("examples/tickets/witness.json"));
  assert.deepEqual(open({ extra: [base] }).derive(q).matches, []);
  assert.deepEqual(verify(addition, [base]).added, ["Split"]);
  const engine = open({ extra: [base, addition] });
  temporary((dir) => {
    const project = join(dir, "result");
    const page = engine.derive(q, project);
    assert.ok(page.saturated);
    assert.deepEqual(page.implications.find((item) => item.rule === "Split").hide, [1, 2]);
    const [hit] = page.matches;
    const [head, tail] = hit.witnesses;
    assert.notEqual(head, tail);
    assert.deepEqual(hit.rows, [
      ["HeadTicket", [], [head, 7]],
      ["Remaining", [], [tail, 7]],
      ["Concatenate", [], [7, head, tail]],
    ]);
    assert.deepEqual(hit.proof.map((s) => s.rule), ["Split"]);
    assert.ok(page.known.every(([, , ports]) => ports.every((n) => n === 7)));
    const withMatch = (patch) => engine.derive({ ...q, match: { ...q.match, ...patch } });
    assert.deepEqual(withMatch({ existential: false }).matches, []);
    assert.deepEqual(withMatch({ bind: { 0: 7, 1: head } }).matches, []);
    assert.deepEqual(withMatch({ rows: [q.match.rows[0]] }).matches[0].witnesses, [head]);
    const missing = engine.derive({ ...q, given: [] });
    assert.deepEqual(missing.matches, []);
    const [provider] = missing.providers;
    assert.equal(provider.rule, "Split");
    assert.ok(provider.typed && provider.guard && provider.granted);
    assert.deepEqual(provider.needs, q.given);
    assert.deepEqual(provider.missing, q.given);
    assert.deepEqual(provider.rows, hit.rows);
    assert.deepEqual(provider.witnesses, hit.witnesses);
    assert.deepEqual(page.providers[0].missing, []);
    assert.deepEqual(withMatch({ existential: false }).providers, []);
    assert.deepEqual(withMatch({ bind: { 0: 7, 1: head } }).providers, []);
    const inconsistent = structuredClone(q.match.rows);
    inconsistent[1][2][0] = 1;
    assert.deepEqual(withMatch({ rows: inconsistent }).providers, []);
    assert.ok(!engine.derive({ ...q, goals: [hit.rows[0]] }).goals[0].established);
    const root = join(project, "src/evolve/specs");
    appendFileSync(join(root, "Lib.antt"), "pub mod Consume\n");
    writeFileSync(join(root, "Consume.antt"), `from Rattle.laws.specs.Model use State, Value, All, atom
from Rattle.evolve.specs.Catalog use world
from Rattle.evolve.specs.Keys use Concatenate
from Rattle.evolve.specs.Question use assumptions, obtain
from std.List use [], ◌∷◌, ◌++◌
from std.Path use ◌≡◌, refl, sym, ◌∙◌

pub reuse : (s : State) → All world s assumptions → (h t : Value) × (s 7 ≡ h ++ t)
reuse s facts =
    let result = obtain [ atom Concatenate [] [ 7, ${head}, ${tail} ] ] refl s facts in
    let eq = result.2 7 refl in
    (result.0 ${head}, result.0 ${tail}, sym eq ∙ result.1.0)
`);
    invoke(process.env.ANTT, ["check", "-j", "4", "src"], project);
  });
});

test("a wider implementation reuses the law without erasing the caller's necessary input restriction", () => {
  const original = "examples/tickets/library";
  const extension = "examples/tickets/wider";
  const graph = JSON.parse(text("examples/tickets/first.json"));
  const earlier = open({ extra: [original] });
  assert.throws(() => earlier.plan(graph), /No runnable/);
  const guarded = { ...graph, requires: [["Stocked", []]] };
  assert.deepEqual(earlier.plan(guarded).schedule, graph.nodes);
  assert.deepEqual(verify(extension, [original]).added, ["AvailableHead"]);
  const engine = open({ extra: [original, extension] });
  assert.deepEqual(engine.plan(guarded).schedule, graph.nodes);
  const now = engine.build(graph);
  assert.deepEqual(now.receipt.key.plan.schedule, [["AvailableHead", [], [1, 0]]]);
  const oldCaller = engine.build({ ...guarded, steps: [{ rule: "AvailableHead" }] });
  for (const input of ["", "T", "Tickets"]) {
    const total = engine.run(now, { input });
    const restricted = engine.run(oldCaller, { input });
    assert.equal(total.status, 0);
    assert.equal(restricted.status, input ? 0 : 2);
    assert.equal(total.stdout.toString(), input.slice(0, 1));
    assert.deepEqual(total.stdout, restricted.stdout);
  }
});
