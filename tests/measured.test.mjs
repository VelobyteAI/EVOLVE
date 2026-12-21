import assert from "node:assert/strict";
import { test } from "node:test";
import { collect, text, workspace } from "../framework/host/package.mjs";
import { cpSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { open } from "../framework/host/engine.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { verify } from "../framework/host/admit.mjs";
import { measure, objective, result } from "../framework/host/measure.mjs";

test("enforce paired observations, declared count, positive deltas and minimum gain", () => {
  function wins(old, fresh) {
    return temporary((dir) =>
      result(workspace(dir, collect(["library"])), { pairs: 3, minimumBasisPoints: 100 }, { old, fresh }),
    ).passed;
  }
  assert.equal(wins([100, 200, 300], [98, 198, 298]), true);
  assert.equal(wins([100, 200, 300], [99, 199, 299]), false);
  assert.equal(wins([100, 200, 300], [50, 98, 400]), false);
  assert.equal(wins([100, 200, 300], [40]), false);
});

test("a wrapper cannot reach into another implementation's private crate", () => {
  assert.throws(() => verify("tests/fixtures/measured"), /native_Postings/);
});

test("a paired workload runs two checked images while a verbatim copy earns no admission", () => {
  temporary((folder) => {
    cpSync("tests/fixtures/measured", folder, { recursive: true });
    writeFileSync(join(folder, "PassThrough", "body.rt"), text("library/Postings/body.rt"));
    writeFileSync(join(folder, "PassThrough", "invariants.antt"),
      text("library/Postings/invariants.antt").replaceAll("NativePostings", "NativePassThrough")
        .replaceAll("_Postings", "_PassThrough"));
    assert.throws(() => verify(folder), /unchanged baseline/);
    const engine = open({ extra: [folder] });
    const profile = objective(collect([folder]).files.PassThrough);
    const samples = measure(engine, "PassThrough", profile);
    const decision = temporary((dir) => result(workspace(dir, collect(["library", folder])), profile, samples));
    assert.equal(samples.old.length, profile.pairs);
    assert.equal(samples.fresh.length, profile.pairs);
    assert.ok(samples.old.every((n) => n > 0) && samples.fresh.every((n) => n > 0));
    assert.notEqual(samples.base, samples.candidate);
    assert.ok(decision.beforeNs > 0 && decision.afterNs > 0);
  });
});
