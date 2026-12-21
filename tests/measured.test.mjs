import assert from "node:assert/strict";
import { test } from "node:test";
import { collect, workspace } from "../framework/host/package.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { verify } from "../framework/host/admit.mjs";
import { result } from "../framework/host/measure.mjs";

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

test("a forwarding wrapper cannot claim a speed gain for the identical native program", () => {
  assert.throws(() => verify("tests/fixtures/measured"), /Identical executable|No gain/);
});
