import { test } from "node:test";
import assert from "node:assert/strict";
import { open, verify } from "../framework/api.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { collect, invoke, text, workspace } from "../framework/host/package.mjs";
import { indexTasks, screen } from "../framework/host/session.mjs";
import { read } from "../framework/host/report.mjs";

test("a second ordinary proof reuses a resolver through a different request and reply format", () => {
  const first = "examples/resolver/library", extra = "examples/resolver/alternative";
  assert.deepEqual(verify(extra, [first]).added, ["UntilZero"]);
  const resolver = JSON.parse(text("examples/resolver/alternative.json"));
  const engine = open({ extra: [first, extra, "examples/families/library"], resolver });
  const source = engine.build(resolver);
  assert.deepEqual([...engine.run(source, { input: Buffer.from([8, 7, 0, 6]) }).stdout], [8, 7]);
  const request = JSON.parse(text("examples/resolver/program.json"));
  const built = engine.build(request);
  assert.deepEqual(built.receipt.key.resolution, {
    worker: engine.resolver.receipt.image,
    candidates: [1, 1, 1, 1, 0, 1, 1, 1, 1],
    reply: [1, 1, 1, 1],
  });
  assert.deepEqual(built.receipt.key.plan.settings, [16, 2]);
  assert.deepEqual([...engine.run(built, { input: "z" }).stdout], [32, 122]);
  assert.throws(() => engine.plan({ ...request, fixed: { 0: 8 } }), /No runnable/);
});

test("a mask that retains every key still has to be the answer to its actual request", () => {
  const name = "Postings";
  temporary((dir) => {
    const w = workspace(dir, collect(["library"]));
    indexTasks(w, name);
    const rows = read(w, "Tasks", "jobs").map(([key, input]) => [key, input, input.slice(1).map(() => 1)]);
    screen(w, { name, rows });
    assert.throws(() => invoke(process.env.ANTT, ["check", "-j", "4", "src"], w.root),
      /Screen.antt:.*(?:Mismatch|Path|refl)/);
  });
});

test("an omitted worker exchange cannot fall back to accepting every key", () => {
  temporary((dir) => {
    const w = workspace(dir, collect(["library"]));
    screen(w, { name: "Postings", rows: [] });
    assert.throws(() => invoke(process.env.ANTT, ["check", "-j", "4", "src"], w.root),
      /Screen.antt:.*(?:Mismatch|Path|refl)/);
  });
});
