import { collect, id, installed, invoke, requireThat, workspace } from "./package.mjs";
import { identity, temporary } from "./artifacts.mjs";
import { open } from "./engine.mjs";
import { measure, objective, result } from "./measure.mjs";

const approvals = new WeakMap();

export function contribution(verified) {
  const approval = approvals.get(verified);
  requireThat(approval && identity(verified) === approval.digest, "Need the unchanged local verification");
  return structuredClone(approval.payload);
}

export function obligations(work, names) {
  const { module, library } = work;
  const checks = [];
  for (const n of names) {
    const files = library.files[n];
    requireThat(files.gain, "Missing gain.antt for " + n);
    module("Gain" + n, files.gain);
    if (files.speed)
      checks.push(`equivalent${n} : Equivalent world library ${id(objective(files).operation)} ${id(n)}
equivalent${n} = Gain${n}.equivalent`);
    else if (files.body && files.rule)
      checks.push(`fresh${n} : BodyGain world library checked ${id(n)}
fresh${n} = Gain${n}.fresh`);
    else if (files.operation || files.property)
      checks.push(`fresh${n} : ${files.property ? "NewProperty" : "NewMeaning"} world library ${id(n)}
fresh${n} = Gain${n}.fresh`);
    if (files.rule)
      checks.push(`useful${n} : Useful world library checked ${id(n)}
useful${n} = Gain${n}.useful`);
    if (files.requires)
      checks.push(`callable${n} : Callable world library ${id(n)}
callable${n} = Gain${n}.callable`);
  }
  module(
    "Admission",
    `from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Gain use NewMeaning, NewProperty, Useful, BodyGain, Callable
from Rattle.laws.specs.Objective use Equivalent
${names.map((n) => "use Rattle.evolve.specs.Gain" + n + " as Gain" + n).join("\n")}

${checks.join("\n\n")}`,
  );
  return invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], work.root);
}

export function verify(folder, base = []) {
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
  temporary((dir) => obligations(workspace(dir, merged), added.names));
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
  const approved = {
    base: identity(existing.files),
    candidate: identity(merged.files),
    added: added.names,
    state: engine.state,
    receipt: engine.index.receipt,
    measurements,
  };
  approvals.set(approved, {
    digest: identity(approved),
    payload: { packages: added.files, subject: identity(added.files) },
  });
  return approved;
}
