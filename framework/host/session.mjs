import { list, id, requireThat, invoke } from "./package.mjs";

export function nat(v) {
  requireThat(
    (Number.isSafeInteger(v) && v >= 0) || (typeof v === "string" && /^(0|[1-9][0-9]*)$/.test(v)),
    "Expected an exact natural number",
  );
  return String(v);
}
export const nums = (xs) => list(xs.map(nat));
export const atom = ([key, args, ports]) => `atom ${id(key)} ${nums(args)} ${nums(ports)}`;
export const graph = (xs) => list(xs.map(atom));

function fields(obj, allowed) {
  requireThat(obj && Object.getPrototypeOf(obj) === Object.prototype, "Expected an object");
  for (const key of Object.keys(obj)) requireThat(allowed.includes(key), "Unknown field " + key);
}

function checkAtoms(work, rows) {
  for (const row of rows) {
    requireThat(
      Array.isArray(row) && row.length === 3 && work.library.operations.includes(row[0]),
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

function relations(work, rows) {
  checkAtoms(work, rows);
  return rows.map(([name, args, ports]) => [name, parameters(work, args), ports]);
}

function bindings(work, obj = {}, isParameter = false) {
  requireThat(obj && Object.getPrototypeOf(obj) === Object.prototype, "Expected binding map");
  return list(Object.entries(obj).map(
    ([i, v]) => `(${nat(i)}, ${isParameter ? parameters(work, [v])[0] : nat(v)})`,
  ));
}

function patterns(work, probe) {
  if (probe === undefined) return "lookFor = []; initialMatch = record { params = []; links = [] }";
  fields(probe, ["rows", "lock", "bind"]);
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
  return `lookFor = ${list(rows)}; initialMatch = record {
      params = ${bindings(work, probe.lock, true)}; links = ${bindings(work, probe.bind)} }`;
}

function formula(data, numeric = false) {
  if (numeric && !Array.isArray(data)) return "(constant " + nat(data) + ")";
  requireThat(Array.isArray(data), "Expected a parameter constraint");
  const [op, x, y] = data;
  if (!numeric && op === "not" && data.length === 2) return "(negate " + formula(x) + ")";
  requireThat(data.length === 3 && typeof op === "string", "Bad constraint arity");
  if (numeric && op === "arg") return `(position ${nat(x)} ${nat(y)})`;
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
  const assumptions = relations(work, given);
  session(work, { nodes: [], goals, hints, rounds, match }, grants, "", table);
  work.module(
    "Question",
    `from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Closure use close, focus
from Rattle.laws.specs.Logic use Consequence
from Rattle.laws.specs.Model use atom, Graph
from Rattle.laws.specs.Report use Data, deductions
${match ? `from Rattle.laws.specs.Coverage use In
from Rattle.laws.specs.Match use Match, matches
from Rattle.laws.specs.Relation use Env, Extends, Occurs, answers
from std.Logic use ◌↔◌` : ""}
from Rattle.laws.specs.Cut use every
from Rattle.laws.specs.Gain use validFact
from std.Path use refl, ◌≡◌
from std.Bool use true
from Rattle.evolve.specs.Session use searchFor, intent
from std.List use [], ◌∷◌

abbrev pub assumptions : Graph
assumptions = ${graph(assumptions)}

pub scoped : every (validFact library) assumptions ≡ true
scoped = refl

abbrev pub conclusions : Graph
conclusions = (close world assumptions (focus searchFor.scope intent.goals) library.rules checked).evidence.known

pub derive : Consequence world assumptions conclusions
derive = (close world assumptions (focus searchFor.scope intent.goals) library.rules checked).evidence.proof

abbrev pub answer : Data
answer = deductions world searchFor assumptions intent
${match ? `
pub exact : (f g : Env) →
    ((m : Match) × In m (matches searchFor.scope.index conclusions intent.lookFor intent.initialMatch)
        × Extends f g m)
      ↔ (Extends f g intent.initialMatch × Occurs f g conclusions intent.lookFor)
exact f g = answers searchFor.scope.index f g conclusions intent.lookFor intent.initialMatch
` : ""}
`,
  );
  invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
}

export function session(work, input, grants, where = "", table, boundary = "") {
  fields(input, [
    "nodes",
    "output",
    "observe",
    "steps",
    "ask",
    "goals",
    "match",
    "order",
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
  } = input;
  const restrictSteps = input.restrictSteps ?? steps.length;
  const order = input.order === undefined ? null : nums(input.order);
  const policy = boundary ? "Boundary.permits" : "λ _. true";
  const permits = order
    ? `λ g. same (outputs g) ${order}${boundary ? " && Boundary.permits g" : ""}`
    : policy;
  const constraints = input.constraints ?? [];
  requireThat(Array.isArray(constraints), "Expected a list of constraints");
  const joint = constraints.length
    ? "restrict " + list(constraints.map((p) => formula(p))) + " ps"
    : "true";
  const accepts = where ? `(${joint}) && allowed (prefix ${restrictSteps} ps)` : joint;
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
    return [row[0], parameters(work, row[1]), [0]];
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
  const index = table
    ? `Index.checked library ${list(table.map(([name, bits]) => `(${id(name)}, ${nums(bits)})`))} refl`
    : "Index.all";
  work.module(
    "Session",
    `from Rattle.laws.specs.Model use atom${input.match ? ", lit, var" : ""}
use Rattle.laws.specs.Index as Index
${table ? "from std.Path use refl" : ""}
from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.laws.specs.Select use Search, automatic
from Rattle.laws.specs.Assignments use specialize, prefix
from Rattle.laws.specs.Release use Intent
from Rattle.laws.specs.Report use Data, browse, catalog, query, choose, analysis, diagnose, outline, sequences
${order ? "from Rattle.laws.specs.Logic use same\nfrom Rattle.laws.specs.Network use outputs" : ""}
from std.List use [], ◌∷◌
from std.Bool use true, false, ◌&&◌
${goals.length ? `from Rattle.laws.specs.Cut use every
from Rattle.laws.specs.Gain use validFact
${!boundary ? "from std.Path use ◌≡◌" : ""}
${!table ? "from std.Path use refl" : ""}` : ""}
${constraints.length ? `from Rattle.laws.specs.Constraint use constant, position, combine, compare, both, either, negate, restrict
from Prim.Native.Nat use ◌+◌, ◌-◌, ◌*◌, ◌/◌, ◌%◌
from native.Bool use eqb, leb, ltb` : ""}
${where ? "from Rattle.evolve.specs.Restriction use allowed" : ""}
${
  boundary
    ? `use Rattle.evolve.specs.Boundary as Boundary
from Rattle.laws.specs.Model use Graph
from std.Logic use ◌↔◌
from std.Path use ◌≡◌

pub reflects : (g : Graph) → (Boundary.permits g ≡ true) ↔ Boundary.obligation g
reflects = Boundary.exact`
    : ""
}

abbrev pub searchFor : Search world
searchFor = record {
    lib = library; checked = checked;
    root = ${graph(relations(work, nodes))};
    domain = ${graph(domain)};
    permitsRun = ${permits};
    callerProof = ${input.interface === "component"};
    visible = ${nums([0, output, ...observe])};
    scope = record { index = ${index}; rounds = ${nat(rounds)}; hints = ${nums(parameters(work, hints))}; grants = ${nums(grants)}; goals = [] }
}

abbrev pub request : Intent
request = record {
    actions = ${list(steps.map(request))};
    accepts = λ ps. ${accepts};
    ask = ${request(ask)}; goals = ${graph(relations(work, goals))};
    ${patterns(work, input.match)};
    outputWire = ${nat(output)}; depth = ${depth === undefined ? "automatic searchFor" : nat(depth)}
}

abbrev pub intent : Intent
intent = ${assigned === null ? "request" : "specialize request " + assigned}
${goals.length ? `
pub wellScoped : every (validFact library) intent.goals ≡ true
wellScoped = refl
` : ""}

abbrev pub inventory : Data
inventory = catalog library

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
program = choose world searchFor intent`,
  );
  if (boundary || where || goals.length) invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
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
from Rattle.evolve.specs.Session use searchFor, intent
from std.Bool use Bool, true, not, ◌&&◌
from std.List use map
from std.Path use ◌≡◌

abbrev pub allowed : Assignment → Bool
allowed = legal world searchFor intent

abbrev pub linkable : Assignment → Bool
linkable = runnable world searchFor intent

abbrev pub executable : Assignment → Bool
executable ps = not searchFor.callerProof && linkable ps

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
