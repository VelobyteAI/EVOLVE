import { join } from "node:path";
import { collect, id, installed, invoke, requireThat, workspace } from "./package.mjs";
import { identity, temporary, tree } from "./artifacts.mjs";
import { open } from "./engine.mjs";
import { measure, objective, result } from "./measure.mjs";
import { saveTheory } from "./theory.mjs";

const approvals = new WeakMap();

export function contribution(verified) {
  const approval = approvals.get(verified);
  requireThat(approval && identity(verified) === approval.digest, "Need the unchanged local verification");
  return structuredClone(approval.payload);
}

export function obligations(work, names) {
  const { module, library } = work;
  const checks = [];
  const types = new Set();
  const prior = library.operations.filter((n) => !names.includes(n));
  module("Prior", work.view(prior));
  function witness(n, label, kind, args) {
    types.add(kind);
    checks.push(`pub ${label}${n} : ${kind} world library ${args}
${label}${n} = Gain${n}.${label}`);
  }
  for (const n of names) {
    const files = library.files[n];
    requireThat(files.gain, "Missing gain.antt for " + n);
    module("Gain" + n, files.gain);
    if (files.speed)
      witness(n, "equivalent", "Equivalent", id(objective(files).operation) + " " + id(n));
    else if (files.body && files.rule) witness(n, "fresh", "BodyGain", "checked " + id(n));
    else if (files.operation || files.property)
      witness(n, "fresh", files.property ? "NewProperty" : "NewMeaning", id(n));
    if (files.rule) witness(n, "useful", "Useful", "checked " + id(n));
    if (files.requires) witness(n, "callable", "Callable", id(n));
  }
  const gains = [...types].filter((t) => t !== "Equivalent");
  module(
    "Admission",
    `from Rattle.evolve.specs.Catalog use world, library, definitions, height
use Rattle.evolve.specs.Prior as Prior
from Rattle.laws.specs.Hierarchy use Extension, extends, layer
from Rattle.laws.specs.Cut use every
from Rattle.laws.specs.Model use member, Nums
from Prim.Native.Nat use ℕ
from std.Bool use true
from std.Path use refl, ◌≡◌
${types.has("Useful") ? "from Rattle.evolve.specs.Checked use checked" : ""}
from Rattle.laws.specs.Gain use ${gains.join(", ")}
${types.has("Equivalent") ? "from Rattle.laws.specs.Objective use Equivalent" : ""}
${names.map((n) => "use Rattle.evolve.specs.Gain" + n + " as Gain" + n).join("\n")}

pub addition : Extension Prior.definitions definitions
addition = record { retains = refl; unchanged = ${"(refl, ".repeat(prior.length)}tt${")".repeat(prior.length)} }

pub preserves : (k : ℕ) (p : Nums) → (layer Prior.definitions Prior.height).defined k ≡ true
    → every (λ j. member j Prior.definitions.keys) ((Prior.definitions.get k).uses p) ≡ true
    → Prior.world k p ≡ world k p
preserves k p = extends Prior.definitions definitions addition Prior.height height k p omega

${checks.join("\n\n")}`,
  );
  return invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], work.root);
}

export function verify(folder, base = [], dest) {
  const roots = [installed("library"), ...base];
  const existing = collect(roots);
  const added = collect([folder]);
  const merged = collect([...roots, folder]);
  requireThat(
    added.names.length && merged.names.length === existing.names.length + added.names.length,
    "Only new packages are eligible",
  );
  const workloads = added.names.filter((n) => added.files[n].speed).map((name) => {
    const profile = objective(added.files[name]);
    requireThat(existing.executable.includes(profile.operation), "Unknown baseline");
    requireThat(added.files[name].body !== existing.files[profile.operation].body,
      "The proposed implementation is the unchanged baseline");
    return { name, profile };
  });
  return temporary((dir) => {
    const work = workspace(dir, merged);
    obligations(work, added.names);
    const proof = identity(tree(join(work.root, "src")));
    const engine = open({ extra: [...base, folder] });
    const measurements = [];
    for (const { name, profile } of workloads) {
      const samples = measure(engine, name, profile);
      const report = temporary((dir) => result(workspace(dir, merged), profile, samples));
      requireThat(report.passed, "No gain on the protected workload: " + JSON.stringify(report));
      measurements.push(report);
    }
    const current = collect([...roots, folder]);
    requireThat(identity(merged.files) === identity(current.files), "Submission changed");
    const subject = { base: identity(existing.files), candidate: identity(merged.files), added: added.names };
    const approved = {
      ...subject, proof, state: engine.state, receipt: engine.index.receipt, measurements,
    };
    if (dest) approved.theory = saveTheory(work, dest, engine.state, subject, "Admission");
    approvals.set(approved, {
      digest: identity(approved),
      payload: { packages: added.files, subject: identity(added.files) },
    });
    return approved;
  });
}
