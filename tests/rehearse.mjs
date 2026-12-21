import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, writeFileSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import assert from "node:assert/strict";
import { tmpdir } from "node:os";
import { route, stage } from "../framework/ci/transition.mjs";
import { sandbox } from "../framework/ci/sandbox.mjs";
import { preview } from "../framework/ci/preview.mjs";
import { identity } from "../framework/host/artifacts.mjs";
import { fixture } from "./fixture.mjs";
import { decision, verifySource } from "../framework/ci/publication.mjs";

const start = Date.now();
const dir = mkdtempSync(join(tmpdir(), "evolve-integration-"));
const repo = join(dir, "project");
const archive = process.env.EVOLVE_TRIAL_DIR && resolve(process.env.EVOLVE_TRIAL_DIR);
if (archive) mkdirSync(archive, { mode: 0o700 });
function retain(name, data) {
  if (archive) writeFileSync(join(archive, name + ".json"), JSON.stringify(data, null, 2) + "\n");
}
function receipt(check) {
  return JSON.parse(readFileSync(join(check.index, "receipt.json")));
}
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

const env = { ...process.env, EVOLVE_HOME: join(dir, "reopened") };
function cli(...args) {
  return JSON.parse(execFileSync(process.execPath, ["framework/host/cli.mjs", ...args], {
    cwd: repo, env, encoding: "utf8",
  }));
}
function file(name, data) {
  const output = join(dir, name);
  writeFileSync(output, JSON.stringify(data));
  return output;
}

const trace = [];
async function submit(branch, root) {
  const started = Date.now();
  const base = git("rev-parse", "HEAD");
  const work = mkdtempSync(join(dir, "trial-"));
  const proposal = join(work, "incoming");
  git("switch", "-qc", branch);
  cpSync(root, join(repo, "library"), { recursive: true });
  git("add", "library");
  git("commit", "-qm", branch);
  const head = git("rev-parse", "HEAD");
  const checked = preview(repo, base, head, started + 600000);
  git("switch", "-q", "main");
  const change = route(repo, base, head);
  assert.equal(change.lane, "library");
  const sources = stage(repo, change, proposal);
  assert.equal(checked.files, sources);
  assert.equal(checked.tree, change.target);
  const previous = process.cwd();
  process.chdir(repo);
  let evidence;
  try {
    evidence = sandbox(proposal, work, started + 600000);
  } finally {
    process.chdir(previous);
  }
  assert.equal(checked.verification, identity(evidence));
  const trial = fixture({
    base, head, tree: change.target, start: started,
    merge(body) {
      assert.equal(git("rev-parse", branch), body.sha);
      const next = git("commit-tree", change.target, "-p", base, "-m", body.commit_message);
      git("update-ref", "refs/heads/main", next, base);
      git("restore", "--source=HEAD", "--staged", "--worktree", ".");
      return next;
    },
  });
  Object.assign(trial.receipt, decision(trial.ticket, change, sources, evidence, started, Date.now()));
  verifySource(repo, trial.ticket, trial.receipt);
  const merged = await trial.attempt(Date.now());
  await assert.rejects(trial.attempt(Date.now()));
  assert.equal(trial.writes.length, 1);
  assert.equal(git("rev-parse", "HEAD"), merged);
  assert.equal(git("rev-parse", "HEAD^"), base);
  assert.equal(git("rev-parse", "HEAD^{tree}"), change.target);
  assert.equal(git("status", "--porcelain"), "");
  env.EVOLVE_HOME = join(work, "reopen");
  const reopened = cli("check");
  assert.deepEqual(reopened.state, evidence.state);
  const recorded = cli("history").admissions.at(-1);
  assert.deepEqual(recorded, { commit: merged, receipt: trial.receipt });
  assert.equal(recorded.receipt.installation, reopened.state.version);
  assert.equal(recorded.receipt.worker, reopened.state.engine);
  retain(branch, {
    preview: checked,
    ticket: trial.ticket,
    verification: evidence,
    decision: trial.receipt,
    writes: trial.writes,
    merged,
    state: reopened.state,
    worker: receipt(reopened),
  });
  trace.push({
    branch, base, head, merged, tree: change.target, sources, verified: identity(evidence),
    preliminary: checked.verification,
    admissionMs: trial.receipt.ended - started, packages: evidence.added,
    reopened: reopened.state.version,
  });
  return reopened;
}

const graph = resolve("examples/index.json");
await submit("factor", "examples/contribution/library");
const found = cli("query", graph).alternatives[0].options.find((o) => o.selectable);
assert.ok(found && found.rule === "Factor");
const one = [{ rule: found.rule, at: found.at }];
const body = { nodes: [["Postings", [], [1, 0]]], steps: one };
const intermediate = file("intermediate", body);
const first = cli("query", intermediate).alternatives[0];
assert.equal(first.options.some((o) => o.rule === "Recycle"), false);
await submit("knowledge", "examples/accumulate/knowledge");
const second = cli("query", intermediate).alternatives[0];
assert.deepEqual(second.nodes, first.nodes);
assert.ok(second.known.some(([key]) => key === "Aligned"));
assert.ok(second.known.some(([key]) => key === "SameLength"));
const before = await submit("reuse", "examples/accumulate/reuse");
const page = cli("query", intermediate);
const reuse = page.alternatives[0].options.find((o) => o.rule === "Recycle");
assert.ok(reuse.selectable && reuse.evidence.some((e) => e.rule === "Normalized"));
const wrong = file("wrong", { nodes: [["Compare", [], [1, 0]]] });
const blocked = cli("query", wrong).alternatives[0].options.find((o) => o.rule === reuse.rule);
assert.ok(!blocked.selectable);
assert.deepEqual(blocked.missing, [["Aligned", [], [0]]]);
const steps = [...one, { rule: reuse.rule, at: reuse.at }];
const index = file("steps", steps);
const factored = cli("check", "--index", file("factor", one));
const active = cli("check", "--index", index);
const workers = [before, factored, active].map((record) => record.state.engine);
assert.equal(new Set(workers).size, 3);
assert.equal(before.state.table, factored.state.table);
assert.equal(before.state.table, active.state.table);
assert.deepEqual(page, cli("query", intermediate, "--index", index));
const schedule = receipt(active).key.plan.schedule;
assert.deepEqual(schedule, [["Substitute", [], [2, 0]], ["Postings", [], [1, 2]]]);
const run = file("run", { ...body, steps });
const built = cli("build", run, "--index", index);
assert.deepEqual(built.receipt.key.plan.schedule, schedule);
const output = execFileSync(process.execPath, [
  "framework/host/cli.mjs", "run", run, "--index", index,
], { cwd: repo, env, input: Buffer.from([2, 2, 3, 0]) });
assert.deepEqual(output, Buffer.from([1, 0, 1]));
const report = {
  mode: "local Git with simulated GitHub API", trace, workers, schedule, output: [...output],
  index: active.state.table, query: identity(page), image: built.receipt.image, elapsedMs: Date.now() - start,
};
if (archive) {
  retain("simulation", report);
  retain("queries", { original: first, withKnowledge: second, withReuse: page, missing: blocked });
  retain("workers", [before, factored, active].map(receipt));
  git("bundle", "create", join(archive, "simulation.bundle"), "--branches");
  git("bundle", "verify", join(archive, "simulation.bundle"));
  cpSync(built.path, join(archive, "program"), { recursive: true });
  cpSync(active.index, join(archive, "worker"), { recursive: true });
}
console.log(JSON.stringify(report, null, 2));
