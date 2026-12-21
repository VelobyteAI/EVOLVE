import assert from "node:assert/strict";
import { test } from "node:test";
import { appendFileSync, copyFileSync, cpSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { open, pin } from "../framework/host/engine.mjs";
import { pack, restore } from "../framework/host/bundle.mjs";
import { verify } from "../framework/host/admit.mjs";
import { text, invoke } from "../framework/host/package.mjs";

const fixture = (name) => JSON.parse(text("examples/letters/" + name + ".json"));
const base = ["examples/letters/base", "examples/letters/library"];
const extra = [...base, "examples/letters/knowledge"];
const scratch = mkdtempSync(join(tmpdir(), "library-"));
const authority = join(scratch, "allow.json");
copyFileSync("examples/letters/grants.json", authority);
const shop = open({ extra, authority });
const limit = text("examples/letters/Limit.antt");
const combined = fixture("combined");
const run = (program, input) => {
  const result = spawnSync(program, [], { input });
  assert.equal(result.status, 0);
  return result.stdout;
};

test("an independent theorem unlocks existing calls, with forward and backward evidence", () => {
  const input = fixture("at-site");
  const blocked = open({ extra: base }).query(input);
  const known = shop.query(input);
  const withProof = shop.index;
  const prior = open({ extra: base }).index;
  assert.deepEqual(withProof.receipt.crates, prior.receipt.crates);
  assert.deepEqual(withProof.receipt.parts, prior.receipt.parts);
  for (const state of blocked.alternatives) {
    const changes = state.options.filter((x) => x.rule === "Pack");
    assert.equal(changes.length, 3);
    for (const change of changes) {
      assert.equal(change.selectable, false);
      assert.deepEqual(change.missing, [["Marked", [], [2]]]);
    }
  }
  assert.equal(known.alternatives.length, 3);
  for (const state of known.alternatives) {
    assert.equal(state.saturated, true);
    assert.equal(state.options.filter((x) => x.rule === "Pack" && x.selectable).length, 3);
    for (const goal of state.goals) {
      assert.ok(goal.established);
      assert.ok(goal.reasons.some((r) => r.rule === "Recognize" && !r.missing.length));
    }
  }
  const bounded = shop.query({ ...input, rounds: 0 });
  assert.equal(bounded.alternatives[0].saturated, false);
  assert.equal(
    bounded.alternatives[0].options.some((x) => x.rule === "Pack" && x.selectable),
    false,
  );
  assert.throws(() => open({ extra: base }).plan(combined), /No runnable/);
  const unsafe = { nodes: [["Compact", [1], [1, 0]]] };
  const direct = shop.query(unsafe).alternatives[0];
  assert.equal(direct.runnable, false);
  assert.deepEqual(direct.unmet, [["Marked", [], [0]]]);
  assert.throws(() => shop.plan(unsafe), /No runnable/);
});

test("a class implication travels to previously unknown operations", () => {
  const theory = ["examples/classes/operations"];
  const input = JSON.parse(text("examples/classes/program.json"));
  const root = { ...input, steps: [] };
  const before = open({ extra: theory }).query(root).alternatives[0];
  assert.deepEqual(
    before.options.map((o) => o.selectable),
    [false, false],
  );
  const after = open({ extra: [...theory, "examples/classes/lemmas"] });
  const next = after.query(root).alternatives[0];
  assert.deepEqual(
    next.options.map((o) => o.selectable),
    [true, true],
  );
  const program = after.build(input);
  assert.deepEqual(program.receipt.key.plan.schedule.slice(1), [
    ["EqualSize", [], [2, 0, 1]],
    ["BothEmpty", [], [3, 2, 1]],
  ]);
  assert.deepEqual(run(after.authorize(program), "a"), Buffer.from([0]));
});

test("joint selection, branching, locks, undo, restriction and Rattle execution", () => {
  const pairs = (x) => shop.query(x, limit).alternatives.map((p) => p.steps.flatMap((s) => s.params));
  const expected = [
    [8, 1],
    [8, 2],
    [8, 4],
    [16, 1],
    [16, 2],
    [32, 1],
  ];
  assert.deepEqual(pairs(combined), expected);
  const narrow = structuredClone(combined);
  narrow.steps[1].lock = { 0: 16 };
  narrow.steps[2].lock = { 0: 2 };
  assert.deepEqual(pairs(narrow), [[16, 2]]);
  const image = shop.build(narrow, limit);
  assert.deepEqual(Object.keys(image.receipt.crates), ["cli", "laws", "unit_Block", "unit_Compact"]);
  assert.deepEqual(image.receipt.key.plan.schedule, [
    ["Block", [16], [2, 0]],
    ["Compact", [2], [1, 2]],
  ]);
  const bytes = Buffer.from([0, 255, 1, 2]);
  assert.deepEqual(run(shop.authorize(image), bytes), Buffer.concat([Buffer.from("AB"), bytes]));
  narrow.steps[1].lock = { 0: 32 };
  assert.deepEqual(pairs(narrow), []);
  assert.deepEqual(pairs(combined), expected);
  assert.equal(shop.query(combined).alternatives.length, 9);
});

test("external joint parameters specialize the original constraints before enumeration", () => {
  const space = shop.space(combined, join(scratch, "theory"), limit);
  copyFileSync("examples/letters/Client.antt", join(space.path, "src/Client.antt"));
  appendFileSync(join(space.path, "src/Lib.antt"), "pub mod Client\n");
  invoke(process.env.ANTT, ["check", "--no-cache", "src"], space.path);
  const point = { ...combined, parameters: [[], [16], [2]] };
  const selected = shop.plan(point, limit);
  assert.deepEqual(
    selected.steps.map((s) => s.params),
    point.parameters,
  );
  const pinned = pin(point, selected);
  assert.deepEqual(shop.plan(pinned, limit), selected);
  assert.throws(() => shop.plan({ ...point, parameters: [[], [32], [2]] }, limit), /No runnable/);
  const clash = structuredClone(point);
  clash.steps[1].lock = { 0: 8 };
  assert.throws(() => shop.plan(clash, limit), /No runnable/);
});

test("shared exports, repeated sites, region filters, ordered connections and hidden witnesses", () => {
  const shared = fixture("shared");
  const fusion = (x) => x.rule === "JoinEnvelope";
  const choices = shop.query(shared).alternatives[0].options.filter(fusion);
  assert.equal(choices.length, 2);
  assert.ok(choices.every((o) => !o.connected && !o.selectable));
  assert.ok(choices.every((o) => !o.topology.ordered && !o.preserves.retained));
  const hidden = { nodes: shared.nodes.slice(0, 2), steps: [{ rule: "JoinEnvelope", at: [2, 1] }] };
  assert.deepEqual(shop.plan(hidden).nodes, [["Envelope", [], [1, 0]]]);
  assert.equal(shop.query({ ...hidden, observe: [2] }).alternatives.length, 0);
  assert.equal(shop.query({ ...hidden, observe: [2] }).blocked[0].options[0].preserves.observable, false);
  const twins = fixture("twins");
  const plan = shop.plan(twins);
  assert.ok(plan.nodes.some((n) => n[0] === "Envelope" && n[2][0] === 2));
  assert.ok(plan.nodes.some((n) => n[0] === "Block" && n[2][0] === 3));
  const region = shop.query({ ...twins, steps: [], ask: { within: [2] } });
  assert.deepEqual(
    region.alternatives[0].options.map((o) => o.at),
    [[2]],
  );
  const wrong = structuredClone(shared);
  wrong.nodes[1][2][1] = 0;
  assert.ok(!shop.query(wrong).alternatives[0].options.some((o) => fusion(o) && o.at[1] === 1));
  for (const nodes of [
    [["Frame", [], [1, 2]]],
    [["Frame", [], [1, 1]]],
    [
      ["Frame", [], [1, 0]],
      ["Frame", [], [1, 0]],
    ],
    [["Frame", [], [1, 0, 0]]],
  ])
    assert.equal(shop.query({ nodes }).valid, false);
});

test("complete default, partial obligations and rights are distinct", () => {
  const input = fixture("default");
  const denied = open({ extra });
  assert.throws(() => denied.plan(input), /No runnable/);
  const options = shop.query(input).alternatives[0].options;
  assert.equal(options[0].selectable, true);
  assert.equal(options[0].runnable, false);
  assert.equal(options[1].runnable, true);
  assert.throws(() => shop.plan({ ...input, depth: 0 }), /No runnable/);
  const program = shop.build(input);
  assert.deepEqual(program.receipt.key.plan.rights, [42]);
  assert.equal(run(shop.authorize(program), "a").toString(), "ABa");
  writeFileSync(authority, "[]");
  assert.throws(() => shop.authorize(program), /grants changed/);
  writeFileSync(authority, "[42]");
  const reopened = open({ extra, authority }).build(input);
  assert.deepEqual(reopened.receipt, program.receipt);
});

test("a caller controls resource sharing across the final schedule", () => {
  const boundary = join(scratch, "Linear.antt");
  copyFileSync("examples/letters/Linear.antt", boundary);
  const limited = open({ extra, authority, boundary });
  const uses = fixture("shared");
  const exposed = limited.query(uses).alternatives[0];
  assert.ok(exposed && !exposed.permitted && !exposed.runnable);
  assert.equal(shop.query(uses).alternatives[0].permitted, true);
  assert.throws(() => limited.plan({ ...uses, depth: 0 }), /No runnable/);
  const input = { ...uses, observe: [], nodes: uses.nodes.slice(0, 2) };
  const program = limited.build(input);
  assert.ok(program.receipt.key.plan.permitted);
  assert.equal(run(limited.authorize(program), "h").toString(), "ABh");
  const saved = pack(limited, program, join(scratch, "policy"));
  const fresh = restore(saved.path, saved.digest, authority);
  assert.deepEqual(fresh.receipt, program.receipt);
  writeFileSync(boundary, "");
  assert.throws(() => limited.authorize(program), /boundary changed/);
  assert.throws(() => open({ extra, authority, boundary }), /Empty boundary/);
});

test("ordinary contribution and EVOLVE's own index", () => {
  const addition = "examples/contribution/library";
  const receipt = verify(addition);
  const def = open({ extra: [addition] });
  assert.equal(receipt.state.engine, def.state.engine);
  const changed = open({
    extra: [addition],
    index: JSON.parse(text("examples/contribution/steps.json")),
  });
  assert.notEqual(def.state.engine, changed.state.engine);
  assert.equal(def.state.table, changed.state.table);
  const input = JSON.parse(text("examples/index.json"));
  const page = def.query(input);
  assert.deepEqual(page, changed.query(input));
  assert.equal(page.alternatives[0].options[0].rule, "Factor");
  const proof = verify("examples/knowledge/library");
  const facts = open({ extra: ["examples/knowledge/library"] });
  assert.equal(proof.state.engine, facts.state.engine);
  const goal = facts.query(JSON.parse(text("examples/knowledge/query.json"))).alternatives[0].goals[0];
  assert.equal(goal.established, true);
});

test("reject a false body, a changed witness, a false proof and a stale cache", () => {
  const dir = join(scratch, "bad");
  cpSync("examples/contribution/library", dir, { recursive: true });
  function change(file, from, to, action) {
    const path = join(dir, file);
    const before = text(path);
    assert.ok(before.includes(from));
    writeFileSync(path, before.replaceAll(from, to));
    try {
      assert.throws(action, /failed|changed/);
    } finally {
      writeFileSync(path, before);
    }
  }
  change("Compare/body.rt", "if t == key", "if t != key", () => verify(dir));
  change("Factor/gain.antt", "[ 0, 1 ]", "[ 0, 1, 2 ]", () => verify(dir));
  change("Factor/proof.antt", "pair k [] = refl", "pair k [] = tt", () => verify(dir));
  const program = shop.build(fixture("default"));
  const path = join(program.path, "receipt.json");
  const previous = text(path);
  const changed = JSON.parse(previous);
  changed.image = "0".repeat(64);
  writeFileSync(path, JSON.stringify(changed));
  try {
    assert.throws(() => shop.authorize(program), /changed/);
    assert.throws(() => shop.build(fixture("default")), /changed/);
  } finally {
    writeFileSync(path, previous);
  }
});
