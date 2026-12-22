import { appendFileSync } from "node:fs";
import { join } from "node:path";
import { list, id, requireThat, invoke } from "./package.mjs";

export function nat(v) {
  requireThat(
    (Number.isSafeInteger(v) && v >= 0) || (typeof v === "string" && /^(0|[1-9][0-9]*)$/.test(v)),
    "Expected an exact natural number",
  );
  return String(v);
}
export const nums = (xs) => list(xs.map(nat));
export const atom = ([key, args, ports]) => `atom ${key === "!" ? 0 : id(key)} ${nums(args)} ${nums(ports)}`;
export const graph = (xs) => list(xs.map(atom));

function fields(obj, allowed) {
  requireThat(obj && Object.getPrototypeOf(obj) === Object.prototype, "Expected an object");
  for (const key of Object.keys(obj)) requireThat(allowed.includes(key), "Unknown field " + key);
}

function checkAtoms(work, rows, signed = false) {
  for (const row of rows) {
    requireThat(
      Array.isArray(row) && row.length === 3 &&
        (work.library.operations.includes(row[0]) || (signed && row[0] === "!")),
      "Unknown or malformed relation " + row?.[0],
    );
  }
}

function parameters(work, args) {
  requireThat(Array.isArray(args), "Expected parameter vector");
  return args.map((value) => {
    if (!value || typeof value !== "object") return nat(value);
    fields(value, ["key"]);
    requireThat(work.library.operations.includes(value.key), "Unknown reference " + value.key);
    return id(value.key);
  });
}

function relations(work, rows, signed = false) {
  checkAtoms(work, rows, signed);
  return rows.map(([name, args, ports]) => [name, parameters(work, args), ports]);
}

function configuration(work, axes, fixed) {
  requireThat(Array.isArray(axes), "Expected caller settings");
  const domains = axes.map((axis) => {
    fields(axis, ["choices", "default"]);
    requireThat(Object.keys(axis).length === 1, "A setting needs choices or an open default");
    if (Object.hasOwn(axis, "choices")) return "choices " + nums(parameters(work, axis.choices));
    return "openFrom " + parameters(work, [axis.default])[0];
  });
  const locks = bindings(work, fixed, true);
  function term(v, head = false) {
    if (!Array.isArray(v)) return "lit " + parameters(work, [head ? { key: v } : v])[0];
    requireThat(v.length === 2 && v[0] === "setting" && Number(nat(v[1])) < axes.length,
      "Unknown caller setting");
    return "var " + nat(v[1]);
  }
  function rows(atoms, signed = false) {
    if (!axes.length) return graph(relations(work, atoms, signed));
    return "map (instantiate values) " + list(atoms.map((row) => {
      requireThat(Array.isArray(row) && row.length === 3 && Array.isArray(row[1]), "Expected an atom");
      const [key, args, ports] = row;
      const tag = signed && key === "!" ? "lit 0" : term(key, true);
      return `record { head = ${tag}; args = ${list(args.map((a) => term(a)))}; ports = ${nums(ports)} }`;
    }));
  }
  return { domains: list(domains), locks, rows };
}

function bindings(work, obj = {}, isParameter = false) {
  requireThat(obj && Object.getPrototypeOf(obj) === Object.prototype, "Expected binding map");
  return list(Object.entries(obj).map(
    ([i, v]) => `(${nat(i)}, ${isParameter ? parameters(work, [v])[0] : nat(v)})`,
  ));
}

function patterns(work, probe) {
  if (probe === undefined)
    return "lookFor = []; initialMatch = record { params = []; links = [] }; existential = false";
  fields(probe, ["rows", "lock", "bind", "existential"]);
  requireThat(probe.existential === undefined || typeof probe.existential === "boolean",
    "Expected a boolean existential flag");
  requireThat(Array.isArray(probe.rows) && probe.rows.length, "Expected a nonempty joint pattern");
  function term(value, head = false) {
    if (Array.isArray(value)) {
      requireThat(value.length === 1, "Expected a single variable");
      return "var " + nat(value[0]);
    }
    if (head && value === "!") return "lit 0";
    return "lit " + parameters(work, [head ? { key: value } : value])[0];
  }
  const rows = probe.rows.map((row) => {
    requireThat(Array.isArray(row) && row.length === 3 && Array.isArray(row[1]) &&
      Array.isArray(row[2]), "Invalid joint pattern");
    return `record { head = ${term(row[0], true)}; args = ${list(row[1].map((x) => term(x)))}; ports = ${nums(row[2])} }`;
  });
  return `lookFor = ${list(rows)}; existential = ${probe.existential ?? false}; initialMatch = record {
      params = ${bindings(work, probe.lock, true)}; links = ${bindings(work, probe.bind)} }`;
}

function formula(data, numeric = false) {
  if (numeric && !Array.isArray(data)) return "(constant " + nat(data) + ")";
  requireThat(Array.isArray(data), "Expected a parameter constraint");
  const [op, x, y] = data;
  if (!numeric && op === "not" && data.length === 2) return "(negate " + formula(x) + ")";
  if (numeric && op === "setting" && data.length === 2) return `(position 0 ${nat(x)})`;
  requireThat(data.length === 3 && typeof op === "string", "Bad constraint arity");
  if (numeric && op === "arg") return `(position ${BigInt(nat(x)) + 1n} ${nat(y)})`;
  if (!numeric && ["and", "or"].includes(op))
    return `(${op === "and" ? "both" : "either"} ${formula(x)} ${formula(y)})`;
  const ops = numeric ? { "+": "+", "*": "*", "-": "-", "/": "/", "%": "%" }
    : { "=": "eqb", "<=": "leb", "<": "ltb" };
  requireThat(Object.hasOwn(ops, op), "Invalid constraint operator");
  const fn = numeric ? `combine (λ a b. a ${ops[op]} b)` : "compare " + ops[op];
  return `(${fn} ${formula(x, true)} ${formula(y, true)})`;
}

export function question(work, input, grants, table) {
  fields(input, ["given", "goals", "hints", "rounds", "match"]);
  const { given = [], goals = [], hints, rounds, match } = input;
  const assumptions = relations(work, given, true);
  session(work, { nodes: [], goals, hints, rounds, match }, grants, "", table);
  work.module(
    "Question",
    `from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Closure use close, names, witnessesFor, wellFormed
from Rattle.laws.specs.Logic use Consequence, covers
from Rattle.laws.specs.Model use atom, Graph, Refines
from Rattle.laws.specs.Network use validFact
from Rattle.laws.specs.Report use Data, deductions, inquiry
${match ? `from Rattle.laws.specs.Coverage use In
from Rattle.laws.specs.Match use Match, matches
from Rattle.laws.specs.Relation use Env, Extends, Occurs, answers
from std.Logic use ◌↔◌` : ""}
from Rattle.laws.specs.Cut use every
from std.Path use refl, ◌≡◌
from std.Bool use true
from Rattle.evolve.specs.Session use searchFor, intent
from std.List use [], ◌∷◌

abbrev pub assumptions : Graph
assumptions = ${graph(assumptions)}

pub scoped : every (validFact library) assumptions ≡ true
scoped = refl

abbrev pub conclusions : Graph
conclusions = (close world assumptions (inquiry searchFor.scope intent) library.rules checked).evidence.known

pub derive : Consequence world assumptions conclusions
derive = (close world assumptions (inquiry searchFor.scope intent) library.rules checked).evidence.proof

pub valid : every (validFact library) conclusions ≡ true
valid = wellFormed world assumptions (inquiry searchFor.scope intent) library.rules checked scoped

abbrev pub joint : Graph
joint = (close world assumptions (inquiry searchFor.scope intent) library.rules checked).context.facts

pub simultaneous : Refines world (names assumptions (inquiry searchFor.scope intent)) joint assumptions
simultaneous = (close world assumptions (inquiry searchFor.scope intent) library.rules checked).context.justifies

pub obtain : (claims : Graph) → covers joint claims ≡ true
    → Refines world (names assumptions (inquiry searchFor.scope intent)) claims assumptions
obtain = witnessesFor world assumptions (inquiry searchFor.scope intent)
    (close world assumptions (inquiry searchFor.scope intent) library.rules checked)

abbrev pub answer : Data
answer = deductions world searchFor assumptions intent
${match ? `
abbrev pub searched : Graph
searched = ${match.existential ? "joint" : "conclusions"}

pub exact : (f g : Env) →
    ((m : Match) × In m (matches searchFor.scope.index searched intent.lookFor intent.initialMatch)
        × Extends f g m)
      ↔ (Extends f g intent.initialMatch × Occurs f g searched intent.lookFor)
exact f g = answers searchFor.scope.index f g searched intent.lookFor intent.initialMatch
` : ""}
`,
  );
  invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
}

export function protocol(name, role) {
  const task = role === "index" ? "Index use screening" : "Project use selection";
  return `use Rattle.laws.specs.Op${name} as Provider
from Rattle.laws.specs.Encoding use Reduction, call
from Rattle.laws.specs.${task} as problem

abbrev pub method : Reduction problem (call Provider.law)
method = Provider.reduction`;
}

export function indexTasks(work, name) {
  work.module("Tasks", `from Rattle.evolve.specs.Catalog use library
from Rattle.laws.specs.Report use Data, k, array, nums
from Rattle.laws.specs.Index use keys
from std.List use [], ◌∷◌, map
${protocol(name, "index")}

abbrev pub jobs : Data
jobs = array (map (λ op. array [ k op.key, nums (method.encode (op.key, keys library)) ]) library.operations)`);
}

export function screen(work, { name, rows }) {
  const calls = rows.map(([key, sent, answer]) =>
    `(${id(key)}, (receive problem Provider.law method (${id(key)}, keys library)
          ${nums(sent)} ${nums(answer)} refl refl).0)`);
  work.module("Screen", `from Rattle.evolve.specs.Catalog use library
from Rattle.laws.specs.Index use keys, checked, Table, Filter
from Rattle.laws.specs.Encoding use receive
from Rattle.laws.specs.Report use Data, k, array, nums
from std.List use [], ◌∷◌, map
from std.Path use refl
${protocol(name, "index")}

abbrev pub table : Table
table = ${list(calls)}

abbrev pub filter : Filter
filter = checked library table refl refl

abbrev pub recorded : Data
recorded = array (map (λ p. array [ k p.0, nums p.1 ]) table)`);
}

export function session(work, input, grants, where = "", table, boundary = "", resolve) {
  fields(input, [
    "nodes",
    "output",
    "observe",
    "steps",
    "ask",
    "goals",
    "match",
    "order",
    "settings",
    "fixed",
    "hints",
    "rounds",
    "depth",
    "requires",
    "parameters",
    "constraints",
    "restrictSteps",
    "interface",
  ]);
  requireThat(
    input.interface === undefined || ["process", "component"].includes(input.interface),
    "Unknown interface",
  );
  const { rules } = work.library;
  const {
    nodes,
    output = 1,
    observe = [],
    steps = [],
    ask = {},
    goals = [],
    hints = [],
    rounds = 16,
    depth,
    settings = [],
    fixed = {},
  } = input;
  const project = configuration(work, settings, fixed);
  work.configured = !!settings.length;
  const restrictSteps = input.restrictSteps ?? steps.length;
  const order = input.order === undefined ? null : nums(input.order);
  const policy = boundary ? "Boundary.permits" : "λ _. true";
  const permits = order
    ? `λ g. same (outputs g) ${order}${boundary ? " && Boundary.permits g" : ""}`
    : policy;
  const constraints = input.constraints ?? [];
  requireThat(Array.isArray(constraints), "Expected a list of constraints");
  const joint = constraints.length
    ? "restrict " + list(constraints.map((p) => formula(p))) + " (values ∷ ps)"
    : "true";
  const accepts = where ? `(${joint}) && allowed (${work.configured ? "values ∷ " : ""}prefix ${restrictSteps} ps)` : joint;
  requireThat(
    Number.isSafeInteger(restrictSteps) && restrictSteps >= 0 && restrictSteps <= steps.length,
    "Invalid restriction prefix",
  );
  const assigned =
    input.parameters === undefined
      ? null
      : list(input.parameters.map((row) => nums(parameters(work, row))));
  const domain = (input.requires ?? []).map((row) => {
    requireThat(
      Array.isArray(row) && row.length === 2,
      "An input requirement needs a name and arguments",
    );
    return [row[0], row[1], [0]];
  });
  checkAtoms(work, domain);
  function request(r) {
    fields(r, ["rule", "at", "within", "lock", "bind"]);
    if (r.rule !== undefined) requireThat(rules.includes(r.rule), "Unknown rule " + r.rule);
    return `record { ids = ${nums(r.rule ? [id(r.rule)] : [])}; sites = ${nums(r.at ?? [])};
            within = ${nums(r.within ?? [])}; locks = ${bindings(work, r.lock, true)}; bindings = ${bindings(work, r.bind)} }`;
  }
  requireThat(typeof where === "string" && (where === "" || where.trim()), "Empty restriction");
  if (where) work.module("Restriction", where);
  if (boundary) work.module("Boundary", boundary);
  work.boundary = boundary;
  work.domain = domain;
  work.observe = observe;
  if (table) screen(work, table);
  const index = table ? "Screen.filter" : "Index.all";
  const routed = resolve && work.configured;
  const setup = `from Rattle.laws.specs.Model use atom, Nums${input.match || work.configured ? ", lit, var" : ""}${work.configured ? ", instantiate, choices, openFrom" : ""}
use Rattle.laws.specs.Project as P
${table ? "use Rattle.evolve.specs.Screen as Screen" : "use Rattle.laws.specs.Index as Index"}
${goals.length || routed ? "from std.Path use refl" : ""}
${(goals.length || routed) && !boundary ? "from std.Path use ◌≡◌" : ""}
${routed ? "from Rattle.laws.specs.Report use nums\nfrom Rattle.laws.specs.Encoding use receive" : ""}
from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Select use Search, automatic
from Rattle.laws.specs.Network use validFact
from Rattle.laws.specs.Assignments use specialize, prefix
from Rattle.laws.specs.Release use Intent
from Rattle.laws.specs.Report use Data, browse, catalog, query, choose, analysis, diagnose, outline, sequences, configurations, unresolved
${order ? "from Rattle.laws.specs.Logic use same\nfrom Rattle.laws.specs.Network use outputs" : ""}
from std.List use [], ◌∷◌${work.configured ? ", map, ◌++◌" : ""}
from std.Bool use true, false, ◌&&◌
${goals.length ? "from Rattle.laws.specs.Cut use every" : ""}
${constraints.length ? `from Rattle.laws.specs.Constraint use constant, position, combine, compare, both, either, negate, restrict
from Prim.Native.Nat use ◌+◌, ◌-◌, ◌*◌, ◌/◌, ◌%◌
from native.Bool use eqb, leb, ltb` : ""}
${where ? "from Rattle.evolve.specs.Restriction use allowed" : ""}
${boundary ? `use Rattle.evolve.specs.Boundary as Boundary
from Rattle.laws.specs.Model use Graph
from std.Logic use ◌↔◌
from std.Path use ◌≡◌` : ""}
${routed ? protocol(resolve.name, "resolver") : ""}
${boundary ? `

pub reflects : (g : Graph) → (Boundary.permits g ≡ true) ↔ Boundary.obligation g
reflects = Boundary.exact` : ""}

abbrev pub subject : Nums → Search world
subject values = record {
    lib = library; checked = checked;
    settings = values;
    root = ${project.rows(nodes)};
    domain = ${project.rows(domain)};
    permitsRun = ${permits};
    callerProof = ${input.interface === "component"};
    visible = ${nums([0, output, ...observe])};
    scope = record { index = ${index}; rounds = ${nat(rounds)}; hints = ${work.configured ? "values ++ " : ""}${nums(parameters(work, hints))}; grants = ${nums(grants)}; goals = []; anchors = []; accepts = validFact library }
}

abbrev pub request : Nums → Intent
request values = record {
    actions = ${list(steps.map(request))};
    accepts = λ ps. ${accepts};
    ask = ${request(ask)}; goals = ${project.rows(goals, true)};
    ${patterns(work, input.match)};
    outputWire = ${nat(output)}; depth = ${depth === undefined ? "automatic (subject values)" : nat(depth)}
}

abbrev pub project : P.Project world
project = record {
    axes = ${project.domains};
    fixed = ${project.locks};
    hints = ${nums(parameters(work, hints))};
    subject = subject;
    intent = ${assigned === null ? "request" : "λ values. specialize (request values) " + assigned}
}
`;
  let active = work.configured ? "P.preferred world project" : "[]";
  let proof = "";
  if (routed) {
    work.module("Session", setup + `
abbrev pub candidates : Data
candidates = nums (method.encode (P.question world project))
`);
    work.resolution = resolve.invoke(work);
    const reply = nums(work.resolution.reply);
    const candidates = nums(work.resolution.candidates);
    active = "P.prefer (P.points project) decision.0";
    appendFileSync(join(work.specs, "Session.antt"), `
pub submitted : ${candidates} ≡ method.encode (P.question world project)
submitted = refl

pub resolved : Provider.law [] [ ${reply}, ${candidates} ]
resolved = refl

abbrev pub decision : (choice : problem.Output) × problem.holds (P.question world project) choice
decision = receive problem Provider.law method (P.question world project)
    ${candidates} ${reply} submitted resolved
`);
    proof = `
pub sameDefault : active ≡ P.preferred world project
sameDefault = P.sameDefault world project decision.0 decision.1
`;
  }
  const body = `

abbrev pub active : Nums
active = ${active}
${proof}

abbrev pub searchFor : Search world
searchFor = subject active

abbrev pub intent : Intent
intent = P.request project active
${goals.length ? `
pub wellScoped : every (validFact library) intent.goals ≡ true
wellScoped = refl
` : ""}

abbrev pub inventory : Data
inventory = catalog library

abbrev pub variants : Data
variants = configurations world project

abbrev pub gaps : Data
gaps = unresolved world project

abbrev pub page : Data
page = query world searchFor intent

abbrev pub patterns : Data
patterns = browse world searchFor intent

abbrev pub branches : Data
branches = outline world searchFor intent

abbrev pub orders : Data
orders = sequences world searchFor intent

abbrev pub possible : Data
possible = analysis world searchFor intent

abbrev pub diagnosis : Data
diagnosis = diagnose world searchFor intent

abbrev pub program : Data
program = choose world searchFor intent`;
  if (routed) appendFileSync(join(work.specs, "Session.antt"), body);
  else work.module("Session", setup + body);
  if (boundary || where || goals.length || routed) invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
}

export function space(work) {
  work.module(
    "Space",
    `from Rattle.laws.specs.Assignments use Assignment, specialize, legal, runnable, respects
from Rattle.evolve.specs.Catalog use world
from Rattle.laws.specs.Coverage use In
from Rattle.laws.specs.Release use family
from Rattle.laws.specs.Report use Data, query, choose
from Rattle.laws.specs.Select use Plan
from Rattle.evolve.specs.Session use searchFor, intent, project, subject
from Rattle.laws.specs.Model use Nums
from Rattle.laws.specs.Project use request
from std.Bool use Bool, true, false, not, ◌&&◌
from std.List use map, [], ◌∷◌
from std.Path use ◌≡◌, refl

abbrev pub allowed : Assignment → Bool
allowed = legal world searchFor intent

abbrev pub linkable : Assignment → Bool
linkable = runnable world searchFor intent

abbrev pub executable : Assignment → Bool
executable ps = not searchFor.callerProof && linkable ps

abbrev pub allowedAt : Nums → Assignment → Bool
allowedAt xs = legal world (subject xs) (request project xs)

abbrev pub linkableAt : Nums → Assignment → Bool
linkableAt xs = runnable world (subject xs) (request project xs)

abbrev pub resolveAt : Nums → Assignment → Data
resolveAt xs choices = choose world (subject xs) (specialize (request project xs) choices)

abbrev pub inspect : Assignment → Data
inspect values = query world searchFor (specialize intent values)

abbrev pub resolve : Assignment → Data
resolve values = choose world searchFor (specialize intent values)

pub exact : (values : Assignment) (p : Plan world searchFor) →
    In p (family world searchFor (specialize intent values)) →
    (intent.accepts values ≡ true) × (map (λ s. s.choice.p) p.steps ≡ values)
exact = respects world searchFor intent
`,
  );
  invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
}
