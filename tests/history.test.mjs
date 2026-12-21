import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { test } from "node:test";
import { temporary } from "../framework/host/artifacts.mjs";
import { benchmark, history, message } from "../framework/host/history.mjs";
import { fixture } from "./fixture.mjs";

test("only matching protected workloads, settings, baselines and observations form a series", () => {
  const measured = {
    baseline: "First", implementation: "Proposal", profile: "example",
    passed: true, beforeNs: 300, afterNs: 200,
    objective: "1".repeat(64), setting: "2".repeat(64), input: "3".repeat(64), output: "4".repeat(64),
    base: "5".repeat(64), candidate: "6".repeat(64), old: [300, 299, 301], fresh: [199, 201, 200],
    private: "omitted",
  };
  assert.throws(() => benchmark({ ...measured, passed: false }));
  assert.throws(() => benchmark({ ...measured, fresh: [] }));
  const row = benchmark(measured);
  assert.ok(!Object.hasOwn(row, "old") && !JSON.stringify(row).includes("omitted"));
  temporary((dir) => {
    const env = {
      HOME: dir, PATH: process.env.PATH, GIT_AUTHOR_NAME: "Fixture", GIT_COMMITTER_NAME: "Fixture",
      GIT_AUTHOR_EMAIL: "local@example.invalid", GIT_COMMITTER_EMAIL: "local@example.invalid",
    };
    const git = (...args) => execFileSync("git", args, { cwd: dir, env, encoding: "utf8" }).trim();
    git("init", "-qb", "main");
    git("commit", "--allow-empty", "-qm", "Start");
    const tree = git("rev-parse", "HEAD^{tree}");
    const { receipt } = fixture({ base: git("rev-parse", "HEAD"), tree });
    git("commit", "--allow-empty", "-qm", message(receipt));
    assert.deepEqual(history(dir).admissions, [{ commit: git("rev-parse", "HEAD"), receipt }]);
    function add(patch, stale = false) {
      const parent = git("rev-parse", "HEAD");
      const commit = message({ parent, tree: stale ? parent : tree, evidence: "9".repeat(64),
        benchmarks: [{ ...row, ...patch }] });
      git("commit", "--allow-empty", "-qm", commit);
    }
    assert.deepEqual(history(dir).comparable, {});
    add({});
    add({ candidate: "7".repeat(64) });
    for (const field of ["objective", "setting", "input", "output", "base"]) add({ [field]: "8".repeat(64) });
    add({}, true);
    git("commit", "--allow-empty", "-qm", message({ ...receipt, worker: "0".repeat(64) }));
    git("commit", "--allow-empty", "-qm", "EVOLVE benchmark invalid");
    const recorded = history(dir);
    assert.equal(recorded.authenticated, false);
    assert.deepEqual(Object.values(recorded.comparable).map((s) => s.length).sort(), [1, 1, 1, 1, 1, 2]);
    assert.equal(recorded.skipped.length, 3);
  });
});
