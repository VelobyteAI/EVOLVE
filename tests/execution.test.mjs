import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { cpSync, writeFileSync } from "node:fs";
import { open } from "../framework/host/engine.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { text } from "../framework/host/package.mjs";
import { compile } from "../framework/host/link.mjs";

function rejected(record, before, after, goal) {
  temporary((dir) => {
    const copy = (source, dest) => cpSync(join(record.path, source), join(dir, dest), { recursive: true });
    copy("parts", "parts");
    copy("evolve", "evolve");
    for (const part of Object.keys(record.receipt.crates)) copy("evidence/" + part, "reuse/" + part);
    const file = join(dir, "evolve/src/lib.rt");
    const body = text(file);
    assert.ok(body.includes(before));
    writeFileSync(file, body.replace(before, after));
    assert.throws(() => compile(dir), goal);
  });
}

test("running the wrong equivalent unit, configuration or wire fails the execution proof", () => {
  const engine = open({ extra: ["examples/letters/base", "examples/letters/library"] });
  const record = engine.build({
    nodes: [
      ["Mark", [], [2, 0]],
      ["Block", [8], [3, 0]],
      ["Concatenate", [], [1, 2, 3]],
    ],
    observe: [3, 2, 3],
  });
  assert.equal(engine.run(record, { input: "z" }).stdout.toString(), "BzBz");
  rejected(record, "unit_Block::verified_Block(&[8]", "unit_Mark::verified_Mark(&[]", /returns-clause-calls/);
  rejected(record, "verified_Block(&[8]", "verified_Block(&[16]", /returns-clause-calls/);
  rejected(record, "project(&v1, &v3, &v2, &v3", "project(&v1, &v3, &v3, &v2", /audit-returns-clause-execution/);
});

test("a pass-through selection can expose the input more than once", () => {
  const engine = open();
  const program = engine.build({ nodes: [], output: 0, observe: [0, 0] });
  assert.deepEqual(program.receipt.key.plan.schedule, []);
  assert.equal(engine.run(program, { input: "same" }).stdout.toString(), "same");
});
