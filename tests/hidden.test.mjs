import assert from "node:assert/strict";
import { test } from "node:test";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { open, verify } from "../framework/api.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { text } from "../framework/host/package.mjs";

test("fusion across a decomposition recovers public conclusions without leaking a private witness", () => {
  temporary((dir) => {
    const authority = join(dir, "permissions");
    const base = ["examples/letters/base", "examples/letters/library"];
    const knowledge = "examples/letters/knowledge";
    const change = "examples/letters/fusion";
    verify(change, [...base, knowledge]);
    const extra = [...base, knowledge, change];
    const config = JSON.parse(text("examples/letters/cross.json"));
    writeFileSync(authority, "[61]");
    const engine = open({ extra, authority });
    const prefix = { ...config, steps: config.steps.slice(0, 3) };
    const prior = open({ extra: [...base, change], authority });
    assert.throws(() => prior.plan(config), /No runnable/);
    assert.ok(!prior.query(prefix).alternatives[0].goals[0].established);
    const answer = engine.query(config, "", join(dir, "evidence"));
    assert.match(text(join(answer.theory.path, "src/evolve/specs/Answer.antt")), /pub agrees/);
    const page = answer.alternatives[0];
    assert.ok(page.goals.every((g) => g.established));
    assert.deepEqual(page.goals[0].proof, page.goals[1].proof);
    const trace = page.goals[0].proof;
    assert.deepEqual(trace.map((e) => e.rule), ["Recognize", "Cross"]);
    const [hidden] = trace[1].witnesses;
    assert.equal(hidden, Object.fromEntries(trace[0].links)[0]);
    assert.ok(page.known.every(([, , ports]) => !ports.includes(hidden)));
    const asked = engine.derive({
      given: [["Cross", [8], [3, 0]]],
      goals: [["Block", [8], [3, hidden]], ["Marked", [], [3]]],
      match: { rows: [["Marked", [], [1]], ["Present", [], [1]]] },
    });
    assert.deepEqual(asked.goals.map((g) => g.established), [false, true]);
    assert.deepEqual(asked.matches[0].proof, asked.goals[1].proof);
    assert.notEqual(asked.goals[1].proof[1].witnesses[0], hidden);
    assert.throws(() => engine.plan({ ...config, observe: [2] }), /No runnable/);
    const shared = { ...config, nodes: [...config.nodes, ["Mark", [], [5, 2]]] };
    shared.steps = config.steps.map((step) => ({
      ...step, at: step.at.map((w) => w === 3 ? 6 : w),
    }));
    assert.throws(() => engine.plan(shared), /No runnable/);
    const result = engine.build(config);
    assert.deepEqual(result.receipt.key.plan.schedule, [["Cross", [8], [3, 0]], ["Compact", [2], [1, 3]]]);
    assert.deepEqual(Object.keys(result.receipt.crates), ["cli", "laws", "unit_Compact", "unit_Cross"]);
    assert.equal(engine.run(result, { input: "z" }).stdout.toString(), "ABAz");
    const direct = { nodes: result.receipt.key.plan.schedule };
    assert.equal(engine.plan(direct).inputEvidence[1].rule, "Cross");
    writeFileSync(authority, "[]");
    assert.throws(() => engine.run(result, { input: "z" }), /grants changed/);
    assert.throws(() => engine.plan(direct), /No runnable/);
    assert.deepEqual(engine.query(direct).alternatives[0].unmet, [["Marked", [], [3]]]);
    writeFileSync(authority, "[61]");
    assert.deepEqual(engine.query(config), open({ extra, authority }).query(config));
  });
});
