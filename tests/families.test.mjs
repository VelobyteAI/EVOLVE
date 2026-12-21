import assert from "node:assert/strict";
import { test } from "node:test";
import { spawnSync } from "node:child_process";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { cpSync, mkdtempSync, writeFileSync } from "node:fs";
import { open } from "../framework/host/engine.mjs";
import { text } from "../framework/host/package.mjs";

test("two independent parameter families overlap without erasing the old one", () => {
  const engine = open({ extra: ["examples/families/library"] });
  const input = JSON.parse(text("examples/families/open.json"));
  const query = engine.query(input);
  assert.equal(query.finite, false);
  const dynamic = engine.plan({
    nodes: [["Tag", ["18446744073709551614"], [1, 0]]],
    steps: [{ rule: "Half" }],
  });
  assert.deepEqual(dynamic.steps[0].params, ["18446744073709551614", "9223372036854775807"]);
  assert.throws(() => engine.plan({ nodes: [["Tag", [5], [1, 0]]], steps: [{ rule: "Half" }] }), /No runnable/);
  const paths = query.alternatives[0].options.filter((o) => o.selectable);
  assert.deepEqual(new Set(paths.map((p) => p.rule)), new Set(["Scale", "Offset", "Half"]));
  const odd = engine.query({ nodes: [["Tag", [5], [1, 0]]], hints: [1, 2, 3, 5] });
  assert.equal(
    odd.alternatives[0].options.some((o) => o.rule === "Half" && o.selectable),
    false,
  );
  const exact = JSON.parse(text("examples/families/exact.json"));
  const record = engine.build(exact);
  assert.equal(record.receipt.key.plan.nodes[0][1][0], "18446744073709551362");
  const ran = spawnSync(engine.authorize(record), [], { input: "q" });
  assert.equal(ran.status, 0);
  assert.deepEqual(ran.stdout, Buffer.from([6, 113]));
  const back = { ...exact, steps: [...exact.steps, { rule: "RecoverScale", at: [1], lock: { 0: 6 } }] };
  assert.deepEqual(engine.plan(back).nodes, input.nodes);
  assert.deepEqual(engine.plan(input).nodes, input.nodes);
});

test("a conditional caller is checked on every invocation", () => {
  const engine = open({ extra: ["examples/letters/base", "examples/letters/library"] });
  const input = JSON.parse(text("examples/letters/boundary.json"));
  const record = engine.build(input);
  const run = (bytes) => spawnSync(engine.authorize(record), [], { input: bytes });
  assert.equal(run("Blue").stdout.toString(), "ABlue");
  for (const value of ["Zed", ""]) {
    const denied = run(value);
    assert.equal(denied.status, 2);
    assert.equal(denied.stdout.length, 0);
  }
  const unrestricted = engine.query({ ...input, requires: [] });
  assert.equal(unrestricted.alternatives.length, 0);
  assert.deepEqual(unrestricted.blocked[0].options[0].missing, [["Marked", [], [0]]]);
  assert.equal(engine.query({ ...input, requires: [["Present", []]] }).valid, false);
});

test("a component accepts statically proven conditions only at a checked Rattle call", () => {
  const engine = open({ extra: ["examples/letters/base", "examples/letters/library"] });
  const graph = JSON.parse(text("examples/caller/program.json"));
  const plan = engine.plan(graph);
  assert.ok(plan.linkable && plan.callerProof && !plan.runnable);
  assert.throws(() => engine.build(graph), /needs --client/);
  assert.equal(engine.query({ ...graph, interface: "process" }).valid, false);
  const record = engine.build(graph, "", "examples/caller");
  const program = engine.authorize(record);
  for (const input of ["", "Hello"]) {
    const result = spawnSync(program, [], { input });
    assert.equal(result.status, 0);
    assert.equal(result.stdout.toString(), "AB" + input);
  }
  const scratch = mkdtempSync(join(tmpdir(), "client-"));
  cpSync("examples/caller", scratch, { recursive: true });
  const caller = join(scratch, "src/main.rt");
  writeFileSync(caller, text(caller).replace("marked.push(66);", "marked.push(67);"));
  assert.throws(() => engine.build(graph, "", scratch), /failed/);
});
