import { cpSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { id, installed, list, text, save, invoke } from "./package.mjs";
import { nums, graph, atom, protocol } from "./session.mjs";
import { certifyPlan } from "./report.mjs";

const template = (name) => text(installed("framework/toolchain", name));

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

function certificate(schedule, output, guarded, caller, exports, previous) {
  const names = ["v0", ...schedule.map(([, , [wire]]) => "v" + wire)];
  const clauses = schedule.map(hypothesis);
  const state = stateOf(schedule);
  const proofs = schedule.map((_, i) => "p" + i);
  return `from Prim.Native.Nat use ℕ
from Rattle.evolve.specs.Catalog use world, library
from Rattle.laws.specs.Model use Value, State, Graph, atom, All
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Input use local, justify
from Rattle.laws.specs.Select use arrange
from Rattle.laws.specs.Orders use Feasible, delivered
from Rattle.laws.specs.Coverage use realized
from Rattle.laws.specs.Execution use Log, Recorded
${[...guarded].map((n) => "use Rattle.laws.specs.Pre" + n + " as Pre" + n).join("\n")}
from Rattle.evolve.specs.Session use searchFor, intent, project, active
from Rattle.laws.specs.Project use valid, configured
from std.Bool use true
${caller ? "use Rattle.evolve.specs.Boundary as Boundary\nfrom Rattle.evolve.specs.Session use reflects" : ""}
from Rattle.laws.specs.Release use Delivers, Joint, observe, start, write, selected, extract
${previous === undefined ? "" : `use Rattle.evolve.specs.Earlier as Earlier
from Rattle.laws.specs.Continuity use Same, carry, reversible, original as prior
from std.List use map
from Rattle.laws.specs.Release use Observes`}
from Rattle.laws.specs.History use Trace, Promised, lift
from Rattle.laws.specs.Logic use weaken
from std.Path use refl, ◌≡◌
from std.List use List, [], ◌∷◌, ◌++◌
from std.Logic use ◌⊎◌

abbrev pub Accepts : Value → Type 0
Accepts input = All world (start input) searchFor.domain

pub configuration : valid project active ≡ true
configuration = configured world project active refl

${schedule.map((a, i) => (guarded.has(a[0]) ? applyEvidence(a, schedule.slice(0, i)) : "")).join("\n")}

abbrev pub Delivered : Value → Value → Type 0
Delivered = Delivers world searchFor intent
${previous === undefined ? "" : `
pub unchanged : Same Earlier.world world (searchFor.root ++ searchFor.domain)
unchanged = ${"(refl, ".repeat(previous)}tt${")".repeat(previous)}

pub previousCaller : (input result : Value) → Delivered input result
    → Observes Earlier.world (searchFor.root ++ searchFor.domain) intent.outputWire input result
previousCaller input result actual =
    prior Earlier.world world (searchFor.root ++ searchFor.domain) intent.outputWire input result
        unchanged actual.3
`}

abbrev pub Observed : Value → Value → List Value → Type 0
Observed = Joint world searchFor intent
${previous === undefined ? "" : `
pub previousExports : (input result : Value) (exports : List Value)
    → Observed input result exports
    → (s : State) × All Earlier.world s (searchFor.root ++ searchFor.domain)
      × (map s searchFor.visible ≡ input ∷ result ∷ exports)
previousExports input result exports actual =
    let original = actual.0.3 in
    let g = searchFor.root ++ searchFor.domain in
    (original.0, carry world Earlier.world g original.0
      (reversible Earlier.world world g unchanged) original.1, actual.2)
`}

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

abbrev pub Executed : Log → Type 0
Executed = Recorded (arrange world searchFor (extract (selected world searchFor intent) refl).graph) searchFor.visible

pub exactSchedule : scheduled ≡ arrange world searchFor (extract (selected world searchFor intent) refl).graph
exactSchedule = refl

pub legalOrder : Feasible world searchFor (extract (selected world searchFor intent) refl).graph scheduled
legalOrder = delivered world searchFor (extract (selected world searchFor intent) refl).graph
    (realized world searchFor intent refl)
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

function code(n) {
  const hex = BigInt(n).toString(16);
  return [...Buffer.from(hex.padStart(hex.length + (hex.length % 2), "0"), "hex")];
}

const tape = "Vec<Vec<Vec<u64>>>";
const wire = "(Vec<u8>, Vec<u64>)";

function wrapper(name, guarded) {
  const key = code(id(name));
  return `mod native_${name};
ghost { from Rattle.laws.specs.Op${name} use accepts as accepts_${name}, arity as arity_${name}, law as law_${name} };
${guarded ? `ghost { from Rattle.laws.specs.Pre${name} use needs as needs_${name} };` : ""}

#[total]
pub fn verified_${name}(args: &[u64], inputs: &[Vec<u8>], mut ports: Vec<Vec<u64>>, mut log: ${tape}) -> (Vec<u8>, ${tape})
    requires { accepts_${name} args.now ≡ true }
    requires { length inputs.now ≡ arity_${name} }
    ${guarded ? `requires { All world (local inputs.now) (needs_${name} args.now) }` : ""}
    ensures { law_${name} args.now (result.0 ∷ inputs.now) }
    ensures calls { result.1 ≡ log ++ [ ${nums(key)} ∷ args.now ∷ ports ] }
{
    let value = native_${name}::run(args, inputs);
    let mut row = Vec::new();
    row.push(digits(&[${key.join(", ")}]));
    row.push(digits(args));
    row.append(&mut ports);
    log.push(row);
    (value, log)
}`;
}

function call([name, args, [out, ...inputs]], guarded) {
  const sig = inputs.map((_, i) => `x${i}: &${wire}, `).join("");
  const values = inputs.map((_, i) => "x" + i + ".now.0");
  const tags = inputs.map((_, i) => "x" + i + ".now.1");
  const row = list([nums(code(id(name))), nums(args), nums(code(out)), ...tags]);
  return `#[total]
fn wire_${out}(${sig}log: ${tape}) -> (${wire}, ${tape})
    ${guarded ? `requires { All world (local ${list(values)}) (needs_${name} ${nums(args)}) }` : ""}
    ensures { world ${id(name)} ${nums(args)} ${list(["result.0.0", ...values])} }
    ensures tag { result.0.1 ≡ ${nums(code(out))} }
    ensures calls { result.1 ≡ log ++ [ ${row} ] }
{
    let tag = digits(&[${code(out).join(", ")}]);
    let mut ports = Vec::new();
    ports.push(tag.clone());
    let mut values: Vec<Vec<u8>> = Vec::new();
${inputs.map((_, i) => `    take_wire(x${i}, &mut values, &mut ports);`).join("\n")}
    let (value, trace) = unit_${name}::verified_${name}(&[${args.join(", ")}], &values, ports, log);
    ((value, tag), trace)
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
${template("drive.rt")}`;
}

function assemble(schedule, output, exports) {
  let last = "log0";
  const steps = schedule.map(([, , [out, ...ins]]) => {
    const args = [...ins.map((i) => "&v" + i), last];
    last = "log" + out;
    return `    let (v${out}, ${last}) = wire_${out}(${args.join(", ")});`;
  });
  const refs = exports.map((_, i) => "x" + i);
  const row = list(["[]", "[]", "[ 0 ]", "out.now.1", ...refs.map((x) => x + ".now.1")]);
  return `#[total]
fn project(out: &${wire}, ${refs.map((x) => x + ": &" + wire + ", ").join("")}mut log: ${tape}) -> (Vec<u8>, Vec<Vec<u8>>, ${tape})
    ensures { result.0 ≡ out.now.0 }
    ensures exports { result.1 ≡ ${list(refs.map((x) => x + ".now.0"))} }
    ensures calls { result.2 ≡ log ++ [ ${row} ] }
{
    let mut tags: Vec<Vec<u64>> = Vec::new();
    tags.push(Vec::new());
    tags.push(Vec::new());
    tags.push(digits(&[0]));
    tags.push(out.1.clone());
    let mut exported: Vec<Vec<u8>> = Vec::new();
${refs.map((x) => "    take_wire(" + x + ", &mut exported, &mut tags);").join("\n")}
    log.push(tags);
    (out.0.clone(), exported, log)
}

#[total]
pub fn audit(input: Vec<u8>) -> (Vec<u8>, Vec<Vec<u8>>, ${tape})
    requires { Accepts input }
    ensures { Observed input result.0 result.1 }
    ensures execution { Executed result.2 }
{
    let v0 = (input, digits(&[0]));
    let log0 = Vec::new();
${steps.join("\n")}
    project(${["&v" + output, ...exports.map((i) => "&v" + i), last].join(", ")})
}

#[total]
pub fn observe(input: Vec<u8>) -> (Vec<u8>, Vec<Vec<u8>>)
    requires { Accepts input }
    ensures { Observed input result.0 result.1 }
{
    let (value, exported, _) = audit(input);
    (value, exported)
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

function proofs(schedule, guarded, output, exports) {
  const calls = schedule.map(([, , [i]]) => `known.wire_${i}-v${i}`);
  const values = ["known.args.input", ...calls.map((k) => k + ".result.0.0")];
  const laws = calls.map((k) => k + ".ensures.value");
  const observed = new Set([output, ...exports, ...schedule.flatMap(([, , ports]) => ports.slice(1))].map(String));
  const tags = calls.flatMap((k, i) => [
    ...(observed.has(String(schedule[i][2][0])) ? [k + ".ensures.tag"] : []),
    k + ".ensures.calls",
  ]).reverse();
  tags.push("known.new-log0.ensures.value");
  if (observed.has("0")) tags.push("known.digits.ensures.value");
  const requirements = schedule.map(([name, , [wire]], i) => {
    if (!guarded.has(name)) return "";
    const goal = `audit-wire_${wire}-v${wire}-requires`;
    const args = [...values.slice(0, i + 1), "known.requires", ...laws.slice(0, i)].join(" ");
    return `pub ${goal} : needs.${goal}-goal
${goal} known = Run.provide${wire} ${args}`;
  });
  return `${requirements.join("\n")}
pub audit-returns : needs.audit-returns-goal
audit-returns known = rw (known.project.ensures.value, known.project.ensures.exports)
    (Run.certify ${[...values, "known.requires", ...laws].join(" ")})

pub audit-returns-clause-execution : needs.audit-returns-clause-execution-goal
audit-returns-clause-execution known = rw (${["known.project.ensures.calls", ...tags].join(", ")}) refl`;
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
    source.push(template("digits.rt"), wrapper(name, files.requires));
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
  save(join(dir, "proofs/Lib.antt"), imports + template("Default.antt"));
  if (files.invariants)
    save(join(dir, "proofs/Invariants.antt"), declarations("Invariants", files.invariants));
}

export function link(work, dest, plan, output, verifyAll) {
  const { schedule } = plan;
  work.domain = plan.domain;
  certifyPlan(work, plan);
  const { files, executable, validators } = work.library;
  const guarded = new Set(executable.filter((n) => files[n].requires));
  work.module("Run", certificate(schedule, output, guarded, work.boundary, work.observe, work.previous));
  if (work.worker) {
    const { name, role } = work.worker;
    work.module("Worker", `from Rattle.laws.specs.Model use Value
from Rattle.evolve.specs.Run use Delivered
from std.List use [], ◌∷◌
from std.Path use subst
${protocol(name, role)}

pub correct : (x : problem.Input) (y : Value) → Delivered (method.encode x) y
    → problem.holds x (method.decode x y)
correct x y proof =
    let original = proof.3 in
    method.correct x y (subst (Provider.law []) (λ i. original.3 i ∷ original.2 i ∷ []) original.1.0)`);
  }
  const entry = join(dest, "evolve");
  mkdirSync(join(entry, "src"), { recursive: true });
  mkdirSync(join(entry, "proofs"));
  if (!plan.callerProof)
    save(join(entry, "proofs/Invariants.antt"), template("Drive.antt"));
  cpSync(work.specs, join(entry, "specs"), { recursive: true });
  const parts = join(dest, "parts");
  mkdirSync(join(parts, "laws/src"), { recursive: true });
  mkdirSync(join(parts, "laws/proofs"));
  save(join(parts, "laws/src/lib.rt"), "#![never_panics]\n");
  save(join(parts, "laws/proofs/Lib.antt"), template("Default.antt"));
  cpSync(work.laws, join(parts, "laws/specs"), { recursive: true });
  const used = new Set(schedule.map(([name]) => name));
  if (!plan.callerProof) for (const [name] of work.domain) used.add(name);
  for (const n of new Set([...executable, ...validators])) {
    if (verifyAll || used.has(n)) unit(parts, n, files[n]);
  }
  save(
    join(entry, "src/lib.rt"),
    [
      template("lib.rt"),
      template("digits.rt"),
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
    template("Lib.antt") + "\n" + proofs(schedule, guarded, output, work.observe) +
      (plan.callerProof ? "" : "\n" + template("Walk.antt")) + "\n",
  );
}

export function compile(dest) {
  invoke("bash", ["framework/toolchain/verdict.sh", dest], installed());
}
