import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { cpSync } from "node:fs";
import { open, verify, linkClient } from "../framework/api.mjs";
import { temporary } from "../framework/host/artifacts.mjs";
import { text } from "../framework/host/package.mjs";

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
