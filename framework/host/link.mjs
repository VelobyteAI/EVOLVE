import { cpSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { id, list, text, save, invoke } from "./package.mjs";
import { nums, graph, atom } from "./session.mjs";

function hypothesis([name, args, ports]) {
  return `world ${id(name)} ${nums(args)} ${list(ports.map((w) => "v" + w))}`;
}

const conjunction = (xs) => xs.reduceRight((tail, x) => "(" + x + ", " + tail + ")", "accepted");
const stateOf = (rows) => rows.reduce((s, [, , [w]]) => `write ${w} v${w} (${s})`, "start v0");

function applyEvidence(row, prefix) {
  const [name, args, [wire, ...inputs]] = row;
  const values = ["v0", ...prefix.map(([, , [w]]) => "v" + w)];
  const proofs = prefix.map((_, i) => "p" + i);
  return `pub provide${wire} : (${values.join(" ")} : Value) →
    Accepts v0 →
    ${prefix.map((a) => hypothesis(a) + " →").join("\n    ")}
    All world (local ${list(inputs.map((w) => "v" + w))}) (Pre${name}.needs ${nums(args)})
provide${wire} ${values.join(" ")} accepted ${proofs.join(" ")} =
    justify world library checked searchFor.scope (${graph(prefix.toReversed())} ++ searchFor.domain)
        (${atom(row)}) refl (${stateOf(prefix)}) ${conjunction(proofs.toReversed())}`;
}

function certificate(schedule, output, guarded, caller, exports) {
  const names = ["v0", ...schedule.map(([, , [wire]]) => "v" + wire)];
  const clauses = schedule.map(hypothesis);
  const state = stateOf(schedule);
  const proofs = schedule.map((_, i) => "p" + i);
  return `from Prim.Native.Nat use ℕ
from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Model use Value, State, Graph, atom, All
from Rattle.evolve.specs.Checked use checked
from Rattle.evolve.specs.Input use local, justify, schedule
${[...guarded].map((n) => "use Rattle.evolve.specs.Pre" + n + " as Pre" + n).join("\n")}
from Rattle.evolve.specs.Session use searchFor, intent
${caller ? "use Rattle.evolve.specs.Boundary as Boundary\nfrom Rattle.evolve.specs.Session use reflects" : ""}
from Rattle.evolve.specs.Release use Delivers, Joint, observe, start, write, selected, extract
from Rattle.evolve.specs.Logic use weaken
from std.Path use refl, ◌≡◌
from std.List use List, [], ◌∷◌, ◌++◌
from std.Logic use ◌⊎◌

abbrev pub Accepts : Value → Type 0
Accepts input = All world (start input) searchFor.domain

${schedule.map((a, i) => (guarded.has(a[0]) ? applyEvidence(a, schedule.slice(0, i)) : "")).join("\n")}

abbrev pub Delivered : Value → Value → Type 0
Delivered = Delivers world searchFor intent

abbrev pub Observed : Value → Value → List Value → Type 0
Observed = Joint world searchFor intent

abbrev pub Processed : Value → Value → ℕ → Type 0
Processed input result code = ((code ≡ 0) × Delivers world searchFor intent input result)
    ⊎ ((code ≡ 2) × (result ≡ []) × ¬ Accepts input)

abbrev scheduled : Graph
scheduled = ${graph(schedule)}

pub exactSchedule : scheduled ≡ schedule (extract (selected world searchFor intent) refl).graph
exactSchedule = refl
${
  caller
    ? `
pub permission : Boundary.obligation scheduled
permission = (reflects scheduled).0 refl
`
    : ""
}

pub certify : (${names.join(" ")} : Value) →
    Accepts v0 →
    ${clauses.map((clause) => clause + " →").join("\n    ")}
    Observed v0 v${output} ${list(exports.map((i) => "v" + i))}
certify ${names.join(" ")} accepted ${proofs.join(" ")} =
    let s : State = ${state} in
    let actual = weaken world (scheduled ++ searchFor.domain)
        ((extract (selected world searchFor intent) refl).graph ++ searchFor.domain)
        refl s ${conjunction(proofs)} in
    observe world searchFor intent refl refl refl refl v0 v${output} ${list(exports.map((i) => "v" + i))}
        (s, actual, refl, refl) refl`;
}

function wrapper(name, guarded) {
  return `mod native_${name};
ghost { from Rattle.evolve.specs.Op${name} use accepts as accepts_${name}, arity as arity_${name}, law as law_${name} };
${guarded ? `ghost { from Rattle.evolve.specs.Pre${name} use needs as needs_${name} };` : ""}

#[total]
fn verified_${name}(args: &[u64], inputs: &[Vec<u8>]) -> Vec<u8>
    requires { accepts_${name} args.now ≡ true }
    requires { length inputs.now ≡ arity_${name} }
    ${guarded ? `requires { All world (local inputs.now) (needs_${name} args.now) }` : ""}
    ensures { law_${name} args.now (result ∷ inputs.now) }
{
    native_${name}::run(args, inputs)
}`;
}

function call([name, args, [out, ...inputs]], guarded) {
  const sig = inputs.map((_, i) => `x${i}: &Vec<u8>`).join(", ");
  const copied = inputs.map((_, i) => `x${i}.clone()`).join(", ");
  return `#[total]
fn wire_${out}(${sig}) -> Vec<u8>
    ${guarded ? `requires { All world (local ${list(inputs.map((_, i) => "x" + i + ".now"))}) (needs_${name} ${nums(args)}) }` : ""}
    ensures { world ${id(name)} ${nums(args)} ${list(["result", ...inputs.map((_, i) => "x" + i + ".now")])} }
{
    verified_${name}(&[${args.join(", ")}], &[${copied}])
}`;
}

function decision(name) {
  return `mod test_${name};
ghost { from Rattle.evolve.specs.Op${name} use accepts as valid_${name}, law as property_${name} };

#[total]
fn decide_${name}(args: &[u64], input: &Vec<u8>) -> bool
    requires { valid_${name} args.now ≡ true }
    ensures { (result ≡ true) ↔ property_${name} args.now [ input.now ] }
{
    test_${name}::accept(args, input)
}`;
}

function boundary(domain) {
  const checks = domain.map(
    ([name, args]) => `    if !decide_${name}(&[${args.join(", ")}], &input) {
        return (Vec::new(), 2);
    }`,
  );
  return `#[total]
pub fn process(input: Vec<u8>) -> (Vec<u8>, u8)
    ensures { Processed input result.0 result.1 }
{
${checks.join("\n")}
    (assemble(input), 0)
}`;
}

function assemble(schedule, output, exports) {
  const steps = schedule.map(
    ([, , [out, ...ins]]) => `    let v${out} = wire_${out}(${ins.map((i) => "&v" + i).join(", ")});`,
  );
  const refs = exports.map((_, i) => "x" + i);
  return `#[total]
fn project(${refs.map((x) => x + ": &Vec<u8>").join(", ")}) -> Vec<Vec<u8>>
    ensures { result ≡ ${list(refs.map((x) => x + ".now"))} }
{
    let mut exported: Vec<Vec<u8>> = Vec::new();
${refs.map((x) => "    exported.push(" + x + ".clone());").join("\n")}
    exported
}

#[total]
pub fn observe(v0: Vec<u8>) -> (Vec<u8>, Vec<Vec<u8>>)
    requires { Accepts v0 }
    ensures { Observed v0 result.0 result.1 }
{
${steps.join("\n")}
    let exported = project(${exports.map((i) => "&v" + i).join(", ")});
    (v${output}, exported)
}

#[total]
pub fn assemble(v0: Vec<u8>) -> Vec<u8>
    requires { Accepts v0 }
    ensures { Delivered v0 result }
{
    let (result, _) = observe(v0);
    result
}`;
}

function proofs(schedule, guarded) {
  const values = ["known.args.v0", ...schedule.map(([, , [i]]) => `known.wire_${i}-v${i}.result`)];
  const laws = schedule.map(([, , [i]]) => `known.wire_${i}-v${i}.ensures.value`);
  const requirements = schedule.map(([name, , [wire]], i) => {
    if (!guarded.has(name)) return "";
    const goal = `observe-wire_${wire}-v${wire}-requires`;
    const args = [...values.slice(0, i + 1), "known.requires", ...laws.slice(0, i)].join(" ");
    return `pub ${goal} : needs.${goal}-goal
${goal} known = Run.provide${wire} ${args}`;
  });
  return `${requirements.join("\n")}
pub observe-returns : needs.observe-returns-goal
observe-returns known = rw known.project-exported.ensures.value (Run.certify ${[...values, "known.requires", ...laws].join(" ")})`;
}

export function link(work, dest, plan, output) {
  const { schedule } = plan;
  const { files, executable, validators } = work.library;
  const guarded = new Set(executable.filter((n) => files[n].requires));
  work.module("Run", certificate(schedule, output, guarded, work.boundary, work.observe));
  const entry = join(dest, "evolve");
  mkdirSync(join(entry, "src"), { recursive: true });
  mkdirSync(join(entry, "proofs"));
  cpSync(work.specs, join(entry, "specs"), { recursive: true });
  for (const n of executable) save(join(entry, "src/native_" + n + ".rt"), files[n].body);
  for (const n of validators) save(join(entry, "src/test_" + n + ".rt"), files[n].accept);
  save(
    join(entry, "src/lib.rt"),
    [
      text("framework/toolchain/lib.rt"),
      ...validators.map(decision),
      plan.callerProof ? "" : boundary(work.domain),
      ...executable.map((n) => wrapper(n, guarded.has(n))),
      ...schedule.map((a) => call(a, guarded.has(a[0]))),
      assemble(schedule, output, work.observe),
    ].join("\n\n") + "\n",
  );
  const modules = (names, kind, prefix) => {
    const base = join(entry, "proofs", prefix);
    mkdirSync(base, { recursive: true });
    for (const n of names) save(join(base, "Native" + n + ".antt"), files[n][kind]);
    return (
      names.map((n) => "pub mod Native" + n + "\n").join("") +
      names.map((n) => "pub from Native" + n + " use *\n").join("")
    );
  };
  const imports = modules(
    work.library.names.filter((n) => files[n].proofs),
    "proofs",
    "",
  );
  save(
    join(entry, "proofs/Lib.antt"),
    imports + text("framework/toolchain/Lib.antt") + "\n" + proofs(schedule, guarded) + "\n",
  );
  const invariants = modules(
    work.library.names.filter((n) => files[n].invariants),
    "invariants",
    "Invariants",
  );
  if (invariants) save(join(entry, "proofs/Invariants.antt"), invariants);
}

export function compile(dest) {
  invoke("bash", ["framework/toolchain/verdict.sh", dest], process.cwd());
}
