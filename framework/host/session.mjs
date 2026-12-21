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

export function question(work, input, grants, table) {
  fields(input, ["given", "goals", "hints", "rounds"]);
  const { given = [], goals = [], hints, rounds } = input;
  const assumptions = relations(work, given);
  session(work, { nodes: [], goals, hints, rounds }, grants, "", table);
  work.module(
    "Question",
    `from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.evolve.specs.Closure use close
from Rattle.evolve.specs.Logic use Consequence
from Rattle.evolve.specs.Model use atom, Graph
from Rattle.evolve.specs.Report use Data, deductions
from Rattle.evolve.specs.Session use searchFor, intent
from std.List use [], ◌∷◌

abbrev pub assumptions : Graph
assumptions = ${graph(assumptions)}

abbrev pub conclusions : Graph
conclusions = (close world assumptions searchFor.scope library.rules checked).evidence.known

pub derive : Consequence world assumptions conclusions
derive = (close world assumptions searchFor.scope library.rules checked).evidence.proof

abbrev pub answer : Data
answer = deductions world searchFor assumptions intent.goals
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
    "hints",
    "rounds",
    "depth",
    "requires",
    "parameters",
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
    depth = 4,
  } = input;
  const restrictSteps = input.restrictSteps ?? steps.length;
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
    function bindings(obj = {}, isParameter = false) {
      requireThat(obj && Object.getPrototypeOf(obj) === Object.prototype, "Expected binding map");
      return list(
        Object.entries(obj).map(
          ([i, v]) => `(${nat(i)}, ${isParameter ? parameters(work, [v])[0] : nat(v)})`,
        ),
      );
    }
    return `record { ids = ${nums(r.rule ? [id(r.rule)] : [])}; sites = ${nums(r.at ?? [])};
            within = ${nums(r.within ?? [])}; locks = ${bindings(r.lock, true)}; bindings = ${bindings(r.bind)} }`;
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
    `from Rattle.evolve.specs.Model use atom
use Rattle.evolve.specs.Index as Index
${table ? "from std.Path use refl" : ""}
from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Checked use checked
from Rattle.evolve.specs.Select use Search
from Rattle.evolve.specs.Assignments use specialize, prefix
from Rattle.evolve.specs.Release use Intent
from Rattle.evolve.specs.Report use Data, catalog, query, choose
from std.List use [], ◌∷◌
from std.Bool use true, false
${where ? "from Rattle.evolve.specs.Restriction use allowed" : ""}
${
  boundary
    ? `use Rattle.evolve.specs.Boundary as Boundary
from Rattle.evolve.specs.Model use Graph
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
    permitsRun = ${boundary ? "Boundary.permits" : "λ _. true"};
    callerProof = ${input.interface === "component"};
    visible = ${nums([0, output, ...observe])};
    scope = record { index = ${index}; rounds = ${nat(rounds)}; hints = ${nums(parameters(work, hints))}; grants = ${nums(grants)} }
}

abbrev pub request : Intent
request = record {
    actions = ${list(steps.map(request))};
    accepts = ${where ? "λ ps. allowed (prefix " + restrictSteps + " ps)" : "λ _. true"};
    ask = ${request(ask)}; goals = ${graph(relations(work, goals))};
    outputWire = ${nat(output)}; depth = ${nat(depth)}
}

abbrev pub intent : Intent
intent = ${assigned === null ? "request" : "specialize request " + assigned}

abbrev pub inventory : Data
inventory = catalog library

abbrev pub page : Data
page = query world searchFor intent

abbrev pub program : Data
program = choose world searchFor intent`,
  );
  if (boundary || where) invoke(process.env.ANTT, ["check", "-j", "4", "src"], work.root);
}

export function space(work) {
  work.module(
    "Space",
    `from Rattle.evolve.specs.Assignments use Assignment, specialize, legal, runnable, respects
from Rattle.evolve.specs.Catalog use world
from Rattle.evolve.specs.Coverage use In
from Rattle.evolve.specs.Release use family
from Rattle.evolve.specs.Report use Data, query, choose
from Rattle.evolve.specs.Select use Plan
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
