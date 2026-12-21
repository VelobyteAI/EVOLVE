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
from Rattle.laws.specs.Model use Value, State, Graph, atom, All
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Input use local, justify, schedule
from Rattle.laws.specs.Coverage use realized
${[...guarded].map((n) => "use Rattle.laws.specs.Pre" + n + " as Pre" + n).join("\n")}
from Rattle.evolve.specs.Session use searchFor, intent
${caller ? "use Rattle.evolve.specs.Boundary as Boundary\nfrom Rattle.evolve.specs.Session use reflects" : ""}
from Rattle.laws.specs.Release use Delivers, Joint, observe, start, write, selected, extract
from Rattle.laws.specs.History use Trace, Promised, lift
from Rattle.laws.specs.Logic use weaken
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

abbrev pub Steps : Value → List Value → Value → List (List Value) → ℕ → Type 0
Steps = Trace Accepts Observed

abbrev pub History : Value → List Value → Value → List (List Value) → ℕ → Type 0
History = Trace Accepts (Promised world searchFor intent)

pub original : (state : Value) (events : List Value) (out : Value) (log : List (List Value)) (status : ℕ)
    → Steps state events out log status → History state events out log status
original = lift world searchFor intent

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
    observe world searchFor intent refl (realized world searchFor intent refl) refl refl v0 v${output} ${list(exports.map((i) => "v" + i))}
        (s, actual, refl, refl) refl`;
}

function wrapper(name, guarded) {
  return `mod native_${name};
ghost { from Rattle.laws.specs.Op${name} use accepts as accepts_${name}, arity as arity_${name}, law as law_${name} };
${guarded ? `ghost { from Rattle.laws.specs.Pre${name} use needs as needs_${name} };` : ""}

#[total]
pub fn verified_${name}(args: &[u64], inputs: &[Vec<u8>]) -> Vec<u8>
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
    unit_${name}::verified_${name}(&[${args.join(", ")}], &[${copied}])
}`;
}

function decision(name) {
  return `mod test_${name};
ghost { from Rattle.laws.specs.Op${name} use accepts as valid_${name}, law as property_${name} };

#[total]
pub fn decide_${name}(args: &[u64], input: &Vec<u8>) -> bool
    requires { valid_${name} args.now ≡ true }
    ensures { (result ≡ true) ↔ property_${name} args.now [ input.now ] }
{
    test_${name}::accept(args, input)
}`;
}

function boundary(domain) {
  const checks = domain.map(
    ([name, args]) => `    if !unit_${name}::decide_${name}(&[${args.join(", ")}], input) {
        return false;
    }`,
  );
  return `#[total]
fn allowed(input: &Vec<u8>) -> bool
    ensures { (result ≡ true) ↔ Accepts input.now }
{
${checks.join("\n")}
    true
}
${text("framework/toolchain/drive.rt")}`;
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

function unit(parts, name, files) {
  const dir = join(parts, "unit_" + name);
  mkdirSync(join(dir, "src"), { recursive: true });
  mkdirSync(join(dir, "proofs"));
  const source = ["#![never_panics]"];
  if (files.requires) source.push(
    "ghost { from Rattle.laws.specs.Meanings use world };",
    "ghost { from Rattle.laws.specs.Model use All };",
    "ghost { from Rattle.laws.specs.Input use local };",
  );
  if (files.body) {
    save(join(dir, "src/native_" + name + ".rt"), files.body);
    source.push(wrapper(name, files.requires));
  }
  if (files.accept) {
    save(join(dir, "src/test_" + name + ".rt"), files.accept);
    source.push(decision(name));
  }
  save(join(dir, "src/lib.rt"), source.join("\n") + "\n");
  function declarations(prefix, data) {
    const out = join(dir, "proofs", prefix);
    mkdirSync(out, { recursive: true });
    save(join(out, "Native" + name + ".antt"), data);
    return `pub mod Native${name}\npub from Native${name} use *\n`;
  }
  const imports = files.proofs ? declarations("", files.proofs) : "";
  save(join(dir, "proofs/Lib.antt"), imports + text("framework/toolchain/Default.antt"));
  if (files.invariants)
    save(join(dir, "proofs/Invariants.antt"), declarations("Invariants", files.invariants));
}

export function link(work, dest, plan, output, verifyAll) {
  const { schedule } = plan;
  const { files, executable, validators } = work.library;
  const guarded = new Set(executable.filter((n) => files[n].requires));
  work.module("Run", certificate(schedule, output, guarded, work.boundary, work.observe));
  const entry = join(dest, "evolve");
  mkdirSync(join(entry, "src"), { recursive: true });
  mkdirSync(join(entry, "proofs"));
  if (!plan.callerProof)
    save(join(entry, "proofs/Invariants.antt"), text("framework/toolchain/Drive.antt"));
  cpSync(work.specs, join(entry, "specs"), { recursive: true });
  const parts = join(dest, "parts");
  mkdirSync(join(parts, "laws/src"), { recursive: true });
  mkdirSync(join(parts, "laws/proofs"));
  save(join(parts, "laws/src/lib.rt"), "#![never_panics]\n");
  save(join(parts, "laws/proofs/Lib.antt"), text("framework/toolchain/Default.antt"));
  cpSync(work.laws, join(parts, "laws/specs"), { recursive: true });
  const used = new Set(schedule.map(([name]) => name));
  if (!plan.callerProof) for (const [name] of work.domain) used.add(name);
  for (const n of new Set([...executable, ...validators])) {
    if (verifyAll || used.has(n)) unit(parts, n, files[n]);
  }
  save(
    join(entry, "src/lib.rt"),
    [
      text("framework/toolchain/lib.rt"),
      ...[...guarded].filter((n) => used.has(n)).map(
        (n) => `ghost { from Rattle.laws.specs.Pre${n} use needs as needs_${n} };`,
      ),
      plan.callerProof ? "" : boundary(work.domain),
      ...schedule.map((a) => call(a, guarded.has(a[0]))),
      assemble(schedule, output, work.observe),
    ].join("\n\n") + "\n",
  );
  save(
    join(entry, "proofs/Lib.antt"),
    text("framework/toolchain/Lib.antt") + "\n" + proofs(schedule, guarded) +
      (plan.callerProof ? "" : "\n" + text("framework/toolchain/Walk.antt")) + "\n",
  );
}

export function compile(dest) {
  invoke("bash", ["framework/toolchain/verdict.sh", dest], process.cwd());
}
