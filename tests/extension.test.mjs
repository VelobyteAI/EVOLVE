import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { cpSync, writeFileSync } from "node:fs";
import { obligations, verify } from "../framework/host/admit.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { open, pin } from "../framework/host/engine.mjs";
import { collect, invoke, text, workspace } from "../framework/host/package.mjs";

const family = "examples/separator/family";
const recover = "examples/separator/recover";

test("old choices survive a strict family extension and recovery covers only its original setting", () => {
  const earlier = open();
  const root = { nodes: [["Concatenate", [], [1, 0, 0]]] };
  const pinned = pin(root, earlier.plan(root));
  verify(family);
  const first = open({ extra: [family] });
  const alternative = first.query(root).alternatives[0].options.find((o) => o.rule === "Separated");
  assert.ok(alternative.selectable);
  const chosen = { ...root, steps: [{ rule: alternative.rule, at: alternative.at }] };
  const before = pin(chosen, first.plan(chosen));
  assert.deepEqual(first.plan(before).schedule, [["Separated", [0], [1, 0, 0]]]);
  verify(recover, [family]);
  const lib = open({ extra: [family, recover] });
  assert.deepEqual(lib.plan(pinned).schedule, root.nodes);
  assert.deepEqual(lib.plan(before), first.plan(before));
  const plain = { ...chosen, steps: [...chosen.steps, { rule: "JoinPlain" }] };
  assert.deepEqual(lib.plan(plain).schedule, root.nodes);
  const withGap = JSON.parse(text("examples/separator/program.json"));
  const blocked = lib.query(withGap).alternatives[0].options.find((o) => o.rule === "JoinPlain");
  assert.ok(!blocked.selectable && !blocked.guard);
  assert.throws(() => lib.plan({ ...withGap, steps: [{ rule: "JoinPlain" }] }), /No runnable/);
  for (const [request, expected] of [[pinned, "xyxy"], [before, "xyxy"], [withGap, "xy:xy"]]) {
    const actual = lib.run(lib.build(request), { input: "xy" });
    assert.equal(actual.status, 0);
    assert.equal(actual.stdout.toString(), expected);
  }
});

test("the old setting cannot be the claimed extra point", () => {
  temporary((folder) => {
    cpSync(family, folder, { recursive: true });
    const file = join(folder, "Separated/proof.antt");
    writeFileSync(file, text(file).replace("extra = [ 7 ]", "extra = [ 0 ]"));
    const lib = collect(["library", folder]);
    assert.throws(() => temporary((dir) => obligations(workspace(dir, lib), ["Separated"])),
      /ProofSeparated.antt:.*(?:Mismatch|refl|Path)/);
  });
});

test("an unreachable extra point is provably unable to establish strictness", () => {
  const lib = collect(["library", family]);
  lib.files.Separated.requires = `from Rattle.laws.specs.Model use Graph, Nums, atom, at, denial
from Rattle.laws.specs.Symbols use Concatenate
from native.Bool use eqb
from std.Bool use cond
from std.List use [], ◌∷◌

abbrev pub needs : Nums → Graph
needs p = let a = atom Concatenate [] [ 0, 0, 0 ] in
    cond (eqb (at p 0) 7) [ a, denial a ] []`;
  lib.files.Separated.proof = "from Rattle.laws.specs.Gain use Accessible\n" +
    lib.files.Separated.proof.replace(/abbrev pub strict[^]*?pub sound/, `pub impossible :
    ¬ ((growth : Strict world library old new) × (growth.extra ≡ [ 7 ]))
impossible h =
    let point = h.0.realized in
    let access : Accessible world library new [ 7 ] point.0 = rw h.1 at point.1 in
    access.3.1.0.1 access.3.0

pub sound`);
  temporary((dir) => {
    const project = workspace(dir, lib);
    invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], project.root);
  });
});
