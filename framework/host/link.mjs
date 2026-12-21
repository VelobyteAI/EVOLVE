import { cpSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { id, list, text, save, invoke } from "./package.mjs";
import { nums, graph, atom } from "./session.mjs";

function hypothesis([name,args,ports]) {
    return `world ${id(name)} ${nums(args)} ${list(ports.map(w => "v" + w))}`;
}

const conjunction = xs => xs.reduceRight((tail,x) => "(" + x + ", " + tail + ")", "tt");
const stateOf = rows => rows.reduce((s,[,,[w]]) => `write ${w} v${w} (${s})`, "start v0");

function applyEvidence(row, prefix) {
    const [name,args,[wire,...inputs]] = row;
    const values = ["v0", ...prefix.map(([,,[w]]) => "v" + w)];
    const proofs = prefix.map((_,i) => "p"+i);
    return `pub provide${wire} : (${values.join(" ")} : Value) →
    ${prefix.map(a => hypothesis(a)+" →").join("\n    ")}
    All world (local ${list(inputs.map(w=>"v"+w))}) (Pre${name}.needs ${nums(args)})
provide${wire} ${values.join(" ")} ${proofs.join(" ")} =
    justify world library checked searchFor.scope ${graph(prefix.toReversed())}
        (${atom(row)}) refl (${stateOf(prefix)}) ${conjunction(proofs.toReversed())}`;
}

function certificate(schedule, output, guarded) {
    const names = ["v0", ...schedule.map(([,,[wire]]) => "v" + wire)];
    const clauses = schedule.map(hypothesis);
    const state = stateOf(schedule);
    const proofs = schedule.map((_,i) => "p" + i);
    return `from Prim.Native.Nat use ℕ
from Rattle.entry.specs.Catalog use world, library
from Rattle.entry.specs.Model use Value, State, Graph, atom, All
from Rattle.entry.specs.Checked use checked
from Rattle.entry.specs.Input use local, justify, schedule
${[...guarded].map(n => "use Rattle.entry.specs.Pre"+n+" as Pre"+n).join("\n")}
from Rattle.entry.specs.Session use searchFor, intent
from Rattle.entry.specs.Release use Delivers, deliver, start, write, selected, extract
from Rattle.entry.specs.Logic use weaken
from std.Path use refl, ◌≡◌
from std.List use [], ◌∷◌

${schedule.map((a,i)=>guarded.has(a[0])?applyEvidence(a,schedule.slice(0,i)):"").join("\n")}

abbrev pub Processed : Value → Value → ℕ → Type 0
Processed input result code = (code ≡ 0) × Delivers world searchFor intent input result

abbrev scheduled : Graph
scheduled = ${graph(schedule)}

pub exactSchedule : scheduled ≡ schedule (extract (selected world searchFor intent) refl).graph
exactSchedule = refl

pub certify : (${names.join(" ")} : Value) →
    ${clauses.map(clause => clause + " →").join("\n    ")}
    Delivers world searchFor intent v0 v${output}
certify ${names.join(" ")} ${proofs.join(" ")} =
    let s : State = ${state} in
    let actual = weaken world scheduled (extract (selected world searchFor intent) refl).graph
        refl s ${conjunction(proofs)} in
    deliver world searchFor intent refl refl refl refl v0 v${output} (s, actual, refl, refl)`;
}

function wrapper(name, guarded) {
    return `mod native_${name};
ghost { from Rattle.entry.specs.Op${name} use accepts as accepts_${name}, arity as arity_${name}, law as law_${name} };
${guarded ? `ghost { from Rattle.entry.specs.Pre${name} use needs as needs_${name} };` : ""}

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

function call([name,args,[out,...inputs]], guarded) {
    const sig = inputs.map((_,i) => `x${i}: &Vec<u8>`).join(", ");
    const copied = inputs.map((_,i) => `x${i}.clone()`).join(", ");
    return `#[total]
fn wire_${out}(${sig}) -> Vec<u8>
    ${guarded ? `requires { All world (local ${list(inputs.map((_,i)=>"x"+i+".now"))}) (needs_${name} ${nums(args)}) }` : ""}
    ensures { world ${id(name)} ${nums(args)} ${list(["result", ...inputs.map((_,i) => "x"+i+".now")])} }
{
    verified_${name}(&[${args.join(", ")}], &[${copied}])
}`;
}

function assemble(schedule, output) {
    const steps = schedule.map(([,,[out,...ins]]) =>
        `    let v${out} = wire_${out}(${ins.map(i => "&v"+i).join(", ")});`);
    return `#[total]
fn assemble(v0: Vec<u8>) -> Vec<u8>
    ensures { Processed v0 result 0 }
{
${steps.join("\n")}
    v${output}
}`;
}

function proofs(schedule, guarded) {
    const values = ["known.args.v0", ...schedule.map(([,,[i]]) => `known.wire_${i}-v${i}.result`)];
    const laws = schedule.map(([,,[i]]) => `known.wire_${i}-v${i}.ensures.value`);
    const requirements = schedule.map(([name,,[wire]], i) => {
        if (!guarded.has(name)) return "";
        const goal = `assemble-wire_${wire}-v${wire}-requires`;
        const args = [...values.slice(0,i+1),...laws.slice(0,i)].join(" ");
        return `pub ${goal} : needs.${goal}-goal
${goal} known = Run.provide${wire} ${args}`;
    });
    return `${requirements.join("\n")}
pub assemble-returns : needs.assemble-returns-goal
assemble-returns known = (refl, Run.certify ${[...values, ...laws].join(" ")})`;
}

export function link(work, dest, plan, output) {
    const {schedule} = plan;
    const {files, executable} = work.library;
    const guarded = new Set(executable.filter(n=>files[n].requires));
    work.module("Run", certificate(schedule, output, guarded));
    const entry = join(dest, "entry");
    mkdirSync(join(entry, "src"), {recursive:true});
    mkdirSync(join(entry, "proofs"));
    cpSync(work.specs, join(entry, "specs"), {recursive:true});
    for (const n of executable) save(join(entry, "src/native_" + n + ".rt"), files[n].body);
    save(join(entry, "src/main.rt"), [text("framework/toolchain/main.rt"),
        ...executable.map(n=>wrapper(n,guarded.has(n))), ...schedule.map(a=>call(a,guarded.has(a[0]))), assemble(schedule,output)].join("\n\n") + "\n");
    const modules = (names, kind, prefix) => {
        const base = join(entry, "proofs", prefix);
        mkdirSync(base, {recursive:true});
        for (const n of names) save(join(base, "Native" + n + ".antt"), files[n][kind]);
        return names.map(n => "pub mod Native" + n + "\n").join("") +
            names.map(n => "pub from Native" + n + " use *\n").join("");
    };
    const imports = modules(executable.filter(n => files[n].proofs), "proofs", "");
    save(join(entry, "proofs/Lib.antt"), imports + text("framework/toolchain/Entry.antt") + "\n" + proofs(schedule,guarded) + "\n");
    const invariants = modules(executable.filter(n => files[n].invariants), "invariants", "Invariants");
    if (invariants) save(join(entry, "proofs/Invariants.antt"), invariants);
}

export function compile(dest) {
    invoke("bash", ["framework/toolchain/verdict.sh", dest], process.cwd());
}
