import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { tmpdir } from "node:os";
import { route, stage } from "../framework/ci/transition.mjs";
import { sandbox } from "../framework/ci/sandbox.mjs";
import { identity } from "../framework/host/artifacts.mjs";

const start = Date.now();
const dir = mkdtempSync(join(tmpdir(), "evolve-integration-"));
const proposal = join(dir, "incoming");
const repo = join(dir, "project");
mkdirSync(repo);
for (const name of ["framework", "library", "evolve", ".github", "LICENSE.md", "NOTICE.md"]) {
  cpSync(name, join(repo, name), { recursive: true });
}
const clean = {
  PATH: process.env.PATH,
  HOME: dir,
  GIT_AUTHOR_NAME: "EVOLVE Test",
  GIT_AUTHOR_EMAIL: "evolve@example.invalid",
  GIT_COMMITTER_NAME: "EVOLVE Test",
  GIT_COMMITTER_EMAIL: "evolve@example.invalid",
};
const git = (...args) => execFileSync("git", args, { cwd: repo, env: clean, encoding: "utf8" }).trim();
git("init", "-qb", "main");
git("add", ".");
git("commit", "-qm", "Reviewed fixture");
const base = git("rev-parse", "HEAD");
git("switch", "-qc", "submission");
cpSync("examples/contribution/library", join(repo, "library"), { recursive: true });
git("add", "library");
git("commit", "-qm", "Factor postings using a published intermediate");
const head = git("rev-parse", "HEAD");
git("switch", "-q", "main");
const transition = route(repo, base, head);
assert.equal(transition.lane, "library");
const sources = stage(repo, transition, proposal);
const receipt = sandbox(proposal, dir, start + 600000);
assert.equal(git("rev-parse", "HEAD"), base);
assert.equal(git("rev-parse", "submission"), head);
git("merge", "--squash", "-q", head);
git("commit", "-qm", "Local verified submission");
assert.equal(git("rev-parse", "HEAD^"), base);
assert.equal(git("rev-parse", "HEAD^{tree}"), transition.target);

const env = { ...process.env, EVOLVE_HOME: join(dir, "reopened") };
const graph = join(process.cwd(), "examples/index.json");
const config = join(process.cwd(), "examples/contribution/steps.json");
const cli = (...args) =>
  JSON.parse(
    execFileSync(process.execPath, ["framework/host/cli.mjs", ...args], {
      cwd: repo,
      env,
      encoding: "utf8",
    }),
  );
const before = cli("check");
const page = cli("query", graph);
assert.equal(before.state.engine, receipt.state.engine);
assert.equal(before.state.table, receipt.state.table);
assert.equal(before.state.version, receipt.state.version);
assert.ok(page.alternatives[0].options.some((o) => o.rule === "Factor" && o.selectable));
const active = cli("check", "--index", config);
assert.notEqual(before.state.engine, active.state.engine);
assert.equal(before.state.table, active.state.table);
assert.deepEqual(page, cli("query", graph, "--index", config));
assert.equal(active.state.steps[0].rule, "Factor");
const tested = JSON.parse(readFileSync(join(active.index, "receipt.json"), "utf8"));
assert.deepEqual(tested.key.plan.schedule, [
  ["Substitute", [], [2, 0]],
  ["Compare", [], [1, 2]],
]);
console.log(
  JSON.stringify(
    {
      mode: "local",
      base,
      head,
      tree: transition.target,
      verified: identity(receipt),
      sources,
      baseline: before.state.engine,
      selected: active.state.engine,
      index: active.state.table,
      query: identity(page),
      elapsedMs: Date.now() - start,
    },
    null,
    2,
  ),
);
