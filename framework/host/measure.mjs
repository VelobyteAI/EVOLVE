import { spawnSync } from "node:child_process";
import { digest, identity } from "./artifacts.mjs";
import { text, requireThat } from "./package.mjs";
import { nums, nat } from "./session.mjs";
import { read } from "./report.mjs";

export const objectives = () => JSON.parse(text("framework/ci/objectives.json"));

export function objective(proposal) {
  const request = JSON.parse(proposal.speed);
  const profiles = objectives();
  requireThat(
    Object.keys(request).length === 1 &&
      typeof request.profile === "string" &&
      Object.hasOwn(profiles, request.profile),
    "Select a protected workload by profile",
  );
  return { name: request.profile, ...profiles[request.profile] };
}

export function measure(engine, name, profile) {
  const input = Buffer.from(profile.prefix + profile.block.repeat(profile.copies), "hex");
  const root = { nodes: [[profile.operation, profile.params, [1, 0]]] };
  const base = engine.build(root);
  const next = engine.build({ ...root, steps: [{ rule: name, at: [1] }] });
  const expected = [[name, profile.params, [1, 0]]];
  requireThat(
    identity(next.receipt.key.plan.schedule) === identity(expected),
    "The measured proof must select the offered implementation",
  );
  requireThat(base.receipt.image !== next.receipt.image, "Identical executable");
  function once(record) {
    const program = engine.authorize(record);
    const start = process.hrtime.bigint();
    const run = spawnSync(program, [], {
      input,
      timeout: profile.timeoutMs,
      killSignal: "SIGKILL",
      env: {},
      maxBuffer: 32 << 20,
    });
    const time = Number(process.hrtime.bigint() - start);
    requireThat(run.status === 0 && !run.error && run.stderr.length === 0, "Incomplete benchmark");
    return { output: digest(run.stdout), time };
  }
  const output = once(base).output;
  requireThat(once(next).output === output, "Different benchmark observation");
  const old = [],
    fresh = [];
  for (let i = 0; i < profile.pairs; i++) {
    const order = i % 2 ? [base, next] : [next, base];
    for (const record of order) {
      const run = once(record);
      requireThat(run.output === output, "Unstable benchmark observation");
      (record === base ? old : fresh).push(run.time);
    }
  }
  return {
    profile: profile.name,
    objective: identity(profile),
    input: digest(input),
    output,
    base: base.receipt.image,
    candidate: next.receipt.image,
    old,
    fresh,
  };
}

export function result(work, profile, samples) {
  work.module(
    "Measured",
    `from Rattle.evolve.specs.Objective use improves, median
from Rattle.evolve.specs.Report use Data, array, b, n
from std.List use [], ◌∷◌

abbrev pub decision : Data
decision = array [ b (improves ${nat(profile.pairs)} ${nat(profile.minimumBasisPoints)}
    ${nums(samples.old)} ${nums(samples.fresh)}),
    n (median ${nums(samples.old)}), n (median ${nums(samples.fresh)}) ]`,
  );
  const [passed, beforeNs, afterNs] = read(work, "Measured", "decision");
  return { passed, beforeNs, afterNs, ...samples };
}
