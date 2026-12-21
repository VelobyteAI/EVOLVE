import { test } from "node:test";
import assert from "node:assert/strict";
import { cpSync, renameSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { join } from "node:path";
import { open } from "../framework/host/engine.mjs";
import { text } from "../framework/host/package.mjs";
import { pack, recover } from "../framework/host/bundle.mjs";
import { temporary } from "../framework/host/artifacts.mjs";

test("an offline combined installation reopens without its source, earlier cache or authority", () => {
  temporary((dir) => {
    const root = JSON.parse(text("examples/letters/default.json"));
    const privateRoot = join(dir, "private");
    cpSync("examples/letters/base", privateRoot, { recursive: true });
    cpSync("examples/letters/library", privateRoot, { recursive: true });
    const authority = join(dir, "authority");
    writeFileSync(authority, "[42]");
    const engine = open({ extra: [privateRoot], authority });
    const program = engine.build(root);
    const archive = pack(engine, program, join(dir, "capsule"));
    const info = JSON.parse(text(join(archive.path, "manifest.json")));
    assert.ok(info.sources[0].packages.Postings);
    assert.ok(info.sources[1].packages.Request);
    assert.equal(info.selected.steps[0].rule, "Fallback");
    renameSync(privateRoot, join(dir, "disconnected"));
    assert.throws(() => engine.authorize(program));
    const prior = process.env.EVOLVE_HOME;
    const cwd = process.cwd();
    try {
      process.chdir(archive.path);
      process.env.EVOLVE_HOME = join(dir, "offline");
      const restored = recover(".", archive.digest, authority);
      assert.notEqual(restored.record.path, program.path);
      assert.equal(restored.record.receipt.image, program.receipt.image);
      assert.equal(restored.run({ input: "?" }).stdout.toString(), "AB?");
      const resume = () => spawnSync(process.execPath, [
        "framework/host/cli.mjs", "resume", ".", "--digest", archive.digest, "--grants", authority,
      ], { encoding: "utf8", input: "!" });
      const call = resume();
      assert.equal(call.status, 0, call.stderr);
      assert.equal(call.stdout, "AB!");
      writeFileSync(authority, "[]");
      assert.throws(() => restored.run({ input: "?" }), /grants changed/);
      assert.throws(() => recover(".", archive.digest, authority), /No runnable/);
      assert.notEqual(resume().status, 0);
      process.env.EVOLVE_HOME = join(archive.path, "store");
      assert.throws(() => recover(".", archive.digest, authority), /outside the archive/);
    } finally {
      process.chdir(cwd);
      if (prior === undefined) delete process.env.EVOLVE_HOME;
      else process.env.EVOLVE_HOME = prior;
    }
  });
});
