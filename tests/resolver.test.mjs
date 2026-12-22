import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { open, verify, pack, recover } from "../framework/api.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { collect, text, workspace } from "../framework/host/package.mjs";
import { session } from "../framework/host/session.mjs";

const addition = "examples/resolver/library";
const extra = [addition, "examples/families/library"];
const resolver = JSON.parse(text("examples/resolver/worker.json"));
const input = JSON.parse(text("examples/resolver/program.json"));
const candidates = [0, 0, 0, 0, 1, 0, 0, 0, 0];

test("a contributed resolver constructs the original default, with a replayable worker", () => {
  assert.deepEqual(verify(addition).added, ["FirstReady"]);
  const ordinary = open({ extra });
  assert.equal(ordinary.resolver, undefined);
  const engine = open({ extra, resolver });
  assert.ok(engine.resolver.receipt.image !== engine.index.receipt.image);
  const built = engine.build(input);
  assert.deepEqual(built.receipt.key.resolution, {
    worker: engine.resolver.receipt.image, candidates, reply: [0, 0, 0, 0],
  });
  assert.deepEqual(built.receipt.key.plan.settings, [16, 2]);
  assert.deepEqual(built.receipt.key.plan, ordinary.plan(input));
  assert.deepEqual(engine.run(built, { input: "z" }).stdout, Buffer.from([32, 122]));
  const no = { ...input, fixed: { 0: 8 } };
  assert.throws(() => engine.plan(no), /No runnable/);
  assert.deepEqual(engine.query(no), ordinary.query(no));
  temporary((dir) => {
    const archive = pack(engine, built, join(dir, "project"));
    const reopened = recover(archive.path, archive.digest);
    assert.deepEqual(reopened.record.receipt.key.resolution, built.receipt.key.resolution);
    assert.deepEqual(reopened.run({ input: "z" }).stdout, Buffer.from([32, 122]));
  });
  assert.throws(() => open({ extra, resolver: { nodes: [["Postings", [], [1, 0]]] } }), /Worker|reduction/);
});

test("neither a changed request nor a false reply can be used to resolve a project", () => {
  const lib = collect(["library", ...extra]);
  function rejected(result) {
    assert.throws(() => temporary((dir) => session(
      workspace(dir, lib), input, [], "", null, "", { name: "FirstReady", invoke: () => result },
    )), /Session.antt:.*(?:Mismatch|Path|refl)/);
  }
  rejected({ candidates, reply: [0] });
  rejected({ candidates: [0, 0, 0, 0, 1], reply: [0, 0, 0, 0] });
});
