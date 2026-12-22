import { id, invoke, list, normalize, requireThat } from "./package.mjs";
import { nat } from "./session.mjs";

function encode(node) {
  if (Array.isArray(node)) return "array " + list(node.map(encode));
  if (typeof node === "boolean") return "b " + node;
  if (typeof node === "object") return "k " + nat(node.unknown);
  if (node === "!") return "k 0";
  if (typeof node === "string" && /^[A-Z][A-Za-z0-9]*$/.test(node)) return "k " + id(node);
  return "n " + nat(node);
}

function certificate(work, file, name, data) {
  work.module("Answer", `from Rattle.evolve.specs.${file} use ${name}
from Rattle.laws.specs.Report use Data, array, b, k, n
from std.Bool use true, false
from std.List use [], ◌∷◌
from std.Path use refl, ◌≡◌

abbrev pub recorded : Data
recorded = ${encode(data)}

pub agrees : ${name} ≡ recorded
agrees = refl`);
}

export function certifyPlan(work, p) {
  const instance = (u) => [u.rule, u.params, u.links];
  const evidence = (u) => [...instance(u), u.witnesses ?? []];
  const steps = p.steps.map((s) => [instance(s), s.at, s.evidence.map(evidence)]);
  certificate(work, "Session", "program", [[steps, p.nodes, p.runnable, p.pending, p.rights, p.unmet,
    p.permitted, p.inputEvidence.map(evidence), p.invalidInputs, p.callerProof, p.linkable,
    p.order, p.settings, p.domain], p.schedule]);
}

function reply(work, file, name, certify) {
  const data = read(work, file, name);
  if (certify) {
    certificate(work, file, name, data);
    invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
  }
  return data;
}

export function read(work, file, name) {
  const keys = new Map(work.library.names.map((n) => [id(n), n]));
  keys.set("0", "!");
  const nf = normalize(work, file, name);
  const tokens = nf
    .replaceAll("Rattle.laws.specs.Report.", "")
    .replaceAll("std.Bool.", "")
    .match(/[()]|[^\s()]+/gu);
  let at = 0;
  function parse() {
    const t = tokens[at++];
    if (t === "(") {
      const v = parse();
      requireThat(tokens[at++] === ")", "Unclosed normal form");
      return v;
    }
    if (t === "end") return [];
    if (t === "pair") {
      const x = parse();
      return [x, ...parse()];
    }
    const v = tokens[at++];
    if (t === "b" && ["true", "false"].includes(v)) return v === "true";
    if (t === "k" && /^[0-9]+$/.test(v)) return keys.get(v) ?? { unknown: v };
    if (t === "n" && /^[0-9]+$/.test(v)) return Number.isSafeInteger(+v) ? +v : v;
    throw new Error("Expected concrete EVOLVE data, got " + t + " " + v);
  }
  const result = parse();
  requireThat(at === tokens.length, "Trailing normal form");
  return result;
}

const use = ([rule, params, links, witnesses]) => ({
  rule, params, links, ...(witnesses?.length ? { witnesses } : {}),
});
const step = ([choice, at, evidence]) => ({ ...use(choice), at, evidence: evidence.map(use) });
const topology = ([unique, exported, typed, ordered]) => ({ unique, exported, typed, ordered });
const option = ([
  choice,
  produces,
  needs,
  missing,
  guard,
  connected,
  granted,
  saturated,
  selectable,
  runnable,
  permitted,
  shape,
  [sufficient, realized, aliases, observable, retained, context],
  linkable,
  refuted,
]) => ({
  ...step(choice),
  refuted,
  produces,
  needs,
  missing,
  guard,
  connected,
  granted,
  saturated,
  selectable,
  runnable,
  permitted,
  topology: topology(shape),
  preserves: { sufficient, realized, aliases, observable, retained, context },
  linkable,
});
const reason = ([choice, missing, guard, granted, typed]) => ({ ...use(choice), missing, guard, granted, typed });
const domains = (xs) => xs.map(([d]) =>
  d === undefined ? { inferred: true } : Array.isArray(d) ? { choices: d }
    : d === true ? { open: true, guided: true } : { open: true, default: d },
);
const schema = ([rule, at, bound, links, open, parameters, before, after, needs, rights, hide]) => ({
  rule, at, bound, links, open, parameters: domains(parameters), before, after, needs, rights,
  ...(hide.length ? { hide } : {}),
});
const goal = ([row, established, reasons, sufficient, refuted, denials, proof, counterproof]) => ({
  row, established, refuted, reasons: reasons.map(reason), sufficient: sufficient.map(schema),
  denials: denials.map(reason),
  proof: proof.map(use), counterproof: counterproof.map(use),
});
const plan = ([
  steps,
  nodes,
  runnable,
  pending,
  rights,
  unmet,
  permitted,
  inputEvidence,
  invalidInputs,
  callerProof,
  linkable,
  order,
  settings,
  domain,
]) => ({
  steps: steps.map(step),
  order,
  settings,
  domain,
  nodes,
  runnable,
  pending,
  rights,
  unmet,
  permitted,
  inputEvidence: inputEvidence.map(use),
  invalidInputs,
  callerProof,
  linkable,
});

const knowledge = ([given, known, saturated, evidence, goals, implications, finite, hits, providers]) => ({
  given,
  known,
  saturated,
  evidence: evidence.map(use),
  goals: goals.map(goal),
  implications: implications.map(schema),
  finite,
  matches: hits.map(([parameters, wires, rows, trace, witnesses]) => ({
    parameters, wires, rows, proof: trace.map(use), ...(witnesses.length ? { witnesses } : {}),
  })),
  providers: providers.map(([choice, parameters, wires, rows, needs, missing, guard, granted, typed]) => ({
    ...use(choice), parameters, wires, rows, needs, missing, guard, granted, typed,
  })),
});

export function patterns(work) {
  const [valid, paths] = read(work, "Session", "patterns");
  return { valid, paths: paths.map((xs) => xs.map(schema)) };
}

export function orders(work) {
  const [valid, paths] = read(work, "Session", "orders");
  return { valid, paths: paths.map(([p, alternatives]) => ({
    plan: plan(p),
    alternatives: alternatives.map(([order, permitted, linkable, unmet, evidence]) => ({
      order, permitted, linkable, unmet, evidence: evidence.map(use),
    })),
  })) };
}

function branch([nodes, steps, slots]) {
  return {
    nodes, slots, steps: steps.map(([local, offset, equalities, produces, requires]) => ({
      local: schema(local), offset, equalities, produces, requires,
    })),
  };
}

export function outline(work) {
  const [valid, paths] = read(work, "Session", "branches");
  return {
    valid, scope: "structural-only",
    paths: paths.map(([path, next]) => ({ ...branch(path), next: next.map(branch) })),
  };
}

export function implications(work, certify = false) {
  return knowledge(reply(work, "Question", "answer", certify));
}

function page(data, scope) {
  const [valid, finite, alternatives, failed, shape, rejectedInputs, depth, rounds, hints, settings] = data;
  const blocked = failed.map(([prefix, restriction, options]) => ({
    prefix: plan(prefix),
    restriction,
    options: options.map(option),
  }));
  return {
    scope: scope === "page" ? "current-grants" : "hypothetical-all-grants",
    settings,
    limits: { depth, rounds, hints },
    valid,
    finite,
    blocked,
    topology: topology(shape),
    rejectedInputs,
    alternatives: alternatives.map(([path, facts, options, schemas]) => ({
      ...plan(path),
      ...knowledge(facts),
      patterns: schemas.map(schema),
      options: options.map(option),
    })),
  };
}

export function describe(work, scope = "page", certify = false) {
  return page(reply(work, "Session", scope, certify), scope);
}

export function configurations(work) {
  const [axes, fixed, closed, points] = read(work, "Session", "variants");
  return {
    settings: domains(axes), fixed, closed,
    points: points.map(([values, valid, nodes, query, [path, schedule]]) => ({
      values, valid, nodes, query: page(query, "page"), choice: path ? { ...plan(path), schedule } : null,
    })),
  };
}

function frontier(stopped) {
  return stopped.map(([partial, limit, options]) => ({
    partial: plan(partial), limit, options: options.map(option),
  }));
}

function status(valid, depth, proofs) {
  return !valid ? "invalid" : !depth ? "depth-limit" : !proofs ? "proof-limit" : "unresolved";
}

export function diagnose(work) {
  const [[path, schedule], stopped, completeDepth, completeProofs, exhausted] = read(work, "Session", "diagnosis");
  if (path) return { status: "complete", result: { ...plan(path), schedule } };
  if (work.configured) {
    const [empty, valid, depth, proofs, finished, cases] = read(work, "Session", "gaps");
    return {
      status: empty ? "settings-conflict" : status(valid, depth, proofs),
      completeDepth: depth, completeProofs: proofs, exhausted: finished,
      cases: cases.map(([settings, ok, data, [, leaves, d, p, closed]]) => ({
        settings, status: status(ok, d, p), exhausted: closed,
        query: page(data, "page"), frontier: frontier(leaves),
      })),
    };
  }
  const query = describe(work);
  return {
    status: status(query.valid, completeDepth, completeProofs),
    exhausted, completeDepth, completeProofs,
    query, frontier: frontier(stopped),
  };
}

export function choose(work) {
  const [path, schedule] = read(work, "Session", "program");
  requireThat(
    path,
    "No runnable selection within the stated bounds. Inspect query for conditions and choices.",
  );
  return { ...plan(path), schedule };
}

export function catalog(work) {
  const [operations, rules] = read(work, "Session", "inventory");
  return {
    operations: operations.map(([key, arity, executable, rights, decidable]) => ({
      key,
      id: id(key),
      arity,
      executable,
      rights,
      decidable,
    })),
    rules: rules.map(([id, parameters, before, after, needs, hide, fresh, rights]) => ({
      id,
      parameters: domains(parameters),
      before,
      after,
      needs,
      hide,
      fresh,
      rights,
    })),
  };
}
