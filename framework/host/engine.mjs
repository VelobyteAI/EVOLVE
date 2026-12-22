import { join, resolve } from "node:path";
import { execute } from "./invoke.mjs";
import { collect, installed, workspace, text, requireThat } from "./package.mjs";
import { artifact, checkRecord, digest, hashFile, identity, temporary, tree } from "./artifacts.mjs";
import { catalog, choose, configurations, describe, diagnose, implications, orders, outline, patterns, read } from "./report.mjs";
import { nat, question, session, space, screen, indexTasks } from "./session.mjs";
import { saveTheory } from "./theory.mjs";
import { sourceIdentity } from "./kit.mjs";
import { prepareClient } from "./client.mjs";

const snapshots = new WeakMap();

export function extendsSnapshot(base, next) {
  const a = snapshots.get(base);
  const b = snapshots.get(next);
  return Boolean(
    a &&
      b &&
      a.authority === b.authority &&
      a.framework === b.framework &&
      a.boundary === b.boundary &&
      Object.keys(a.files).every(
        (name) => b.files[name] && identity(b.files[name]) === identity(a.files[name]),
      ),
  );
}

export function sources(engine) {
  const snapshot = snapshots.get(engine);
  requireThat(snapshot, "Unrecognized engine");
  return { roots: snapshot.roots, files: snapshot.files };
}

function immutable(value) {
  if (value && typeof value === "object" && !Object.isFrozen(value)) {
    Object.values(value).forEach(immutable);
    Object.freeze(value);
  }
  return value;
}

export function pin(input, plan) {
  const steps = plan.steps.map(({ rule, at, params, links }) => ({
    rule,
    at,
    lock: Object.fromEntries(params.entries()),
    bind: Object.fromEntries(links),
  }));
  const result = { ...structuredClone(input), steps, order: [...plan.order], depth: 0 };
  if (plan.settings.length) result.fixed = Object.fromEntries(plan.settings.entries());
  delete result.parameters;
  if ((input.steps?.length ?? 0) < steps.length)
    result.restrictSteps = input.restrictSteps ?? input.steps?.length ?? 0;
  return result;
}

function snapshot(library) {
  const { EVOLVE_SDK_DIR, ANTT, EVOLVE_SOURCE } = process.env;
  requireThat(
    EVOLVE_SDK_DIR && ANTT && EVOLVE_SOURCE,
    "Set EVOLVE_SDK_DIR, EVOLVE_SOURCE and ANTT. See README.md for setup.",
  );
  const manifest = hashFile(join(EVOLVE_SDK_DIR, "release.json"));
  requireThat(
    manifest === "1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec",
    "Unrecognized Rattle SDK",
  );
  const source = sourceIdentity(EVOLVE_SOURCE);
  return identity({
    library: library.files,
    framework: tree(installed("framework")),
    manifest,
    source,
    antt: hashFile(ANTT),
    target: "x86_64-linux-v3",
  });
}

function worker(library, version, input, grants, access, index) {
  const node = input?.nodes?.[0];
  const name = node?.[0];
  const role = index ? "resolver" : "index";
  requireThat(library.operations.includes(name) && input.nodes.length === 1 &&
    identity(node) === identity([name, [], [1, 0]]) && (input.output ?? 1) === 1 &&
    !(input.requires?.length || input.observe?.length || input.settings?.length || input.interface === "component"),
    "A worker needs one unconditional input and output");
  return temporary((dir) => {
    const work = workspace(dir, library);
    session(work, input, grants, "", index?.table);
    const plan = choose(work);
    work.worker = { name, role };
    if (!index) indexTasks(work, name);
    const key = { version, input, grants, plan, role };
    if (index) key.index = identity(index.record.receipt);
    const record = artifact(key, work, dir, plan, 1);
    function run(bytes) {
      requireThat(bytes.every((x) => Number.isInteger(x) && x >= 0 && x <= 255), "Invalid worker encoding");
      const program = checkRecord(record);
      access();
      const result = execute(program, record.receipt.image, { input: Buffer.from(bytes), timeout: 30000 });
      requireThat(result.status === 0 && !result.error, "Worker failed");
      return Array.from(result.stdout);
    }
    if (index) {
      return {
        record, name,
        invoke(session) {
          const candidates = read(session, "Session", "candidates");
          return { worker: record.receipt.image, candidates, reply: run(candidates) };
        },
      };
    }
    const rows = read(work, "Tasks", "jobs").map(([key, input]) => [key, input, run(input)]);
    const table = { name, rows };
    screen(work, table);
    const mask = read(work, "Screen", "recorded");
    return { record, table, mask, catalog: catalog(work) };
  });
}

export function open({ base = installed("library"), extra = [], index = [], resolver, authority, boundary } = {}) {
  authority = authority && resolve(authority);
  boundary = boundary && resolve(boundary);
  const contract = boundary ? text(boundary) : "";
  requireThat(!boundary || contract.trim(), "Empty boundary");
  const roots = [base, ...extra].map((x) => resolve(x));
  const library = collect(roots);
  const version = snapshot(library);
  const initialGrants = permissions();
  const configured = !Array.isArray(index) || index.length > 0;
  const root = Array.isArray(index) ? { nodes: [["Postings", [], [1, 0]]], steps: index } : index;
  const check = () => access(initialGrants);
  const engine = immutable(worker(library, version, structuredClone(root),
    configured ? initialGrants : [], check));
  const method = resolver === undefined ? undefined
    : immutable(worker(library, version, structuredClone(resolver), initialGrants, check, engine));
  access(initialGrants);
  requireThat(snapshot(collect(roots)) === version, "Library changed during installation");
  const state = immutable({
    version,
    boundary: digest(contract),
    workers: identity([root, resolver]),
    engine: engine.record.receipt.image,
    steps: engine.record.receipt.key.plan.steps,
    indexRights: engine.record.receipt.key.plan.rights,
    ...(method ? { resolver: method.record.receipt.image, resolverRights: method.record.receipt.key.plan.rights } : {}),
    table: identity(engine.mask),
  });
  const issued = new WeakSet();

  function permissions() {
    return authority ? JSON.parse(text(authority)) : [];
  }

  function access(grants) {
    requireThat(
      !boundary || text(boundary) === contract,
      "Caller boundary changed. Reopen this session.",
    );
    requireThat(
      identity(permissions()) === identity(grants),
      "Operator grants changed. Reopen this session.",
    );
  }

  function current(grants) {
    if (configured || method) access(initialGrants);
    requireThat(snapshot(collect(roots)) === version, "Library changed. Reopen this session.");
    checkRecord(engine.record);
    if (method) checkRecord(method.record);
    access(grants);
  }

  function evaluate(input, where, action, prepare = session, concrete = true) {
    const grants = permissions();
    current(grants);
    return temporary((dir) => {
      const work = workspace(dir, library);
      prepare(work, input, grants, where, engine.table, contract, concrete ? method : undefined);
      const result = action(work, dir, grants);
      current(grants);
      return result;
    });
  }

  function build(input, where = "", client, previous) {
    if (previous) requireThat(extendsSnapshot(previous, api), "Caller installation changed");
    return evaluate(input, where, (work, dir, grants) => {
      const plan = choose(work);
      requireThat(!plan.callerProof || client,
        "A component needs --client with a Rattle proof of its input requirements");
      const key = {
        state,
        input: structuredClone(input),
        grants,
        restriction: digest(where),
        plan,
        role: "program",
      };
      if (work.resolution) key.resolution = work.resolution;
      if (previous) {
        key.previous = previous.state.version;
        const prior = previous.catalog.operations.map((o) => o.key);
        work.module("Earlier", work.view(prior));
        work.previous = input.nodes.length + work.domain.length;
      }
      if (client) key.client = prepareClient(client, join(dir, "entry"));
      const record = immutable(artifact(key, work, dir, plan, input.output ?? 1));
      issued.add(record);
      return record;
    });
  }

  function authorize(record) {
    requireThat(
      issued.has(record) && identity(record.receipt.key.state) === identity(state),
      "Stale installation",
    );
    current(record.receipt.key.grants);
    return checkRecord(record);
  }

  function mount(record) {
    authorize(record);
    return Object.freeze({
      check() {
        const program = checkRecord(record);
        access(record.receipt.key.grants);
        return program;
      },
    });
  }

  function deepen(input, where = "") {
    const fixed = structuredClone(input);
    const grants = permissions();
    let depth = BigInt(nat(fixed.depth ?? 0));
    let rounds = BigInt(nat(fixed.rounds ?? 16));
    const exact = (n) => n <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(n) : String(n);
    const more = (n) => n === 0n ? 1n : 2n * n;
    return (function* () {
      for (;;) {
        current(grants);
        const request = { ...structuredClone(fixed), depth: exact(depth), rounds: exact(rounds) };
        const result = api.diagnose(request, where);
        current(grants);
        const advance = ["depth-limit", "proof-limit"].includes(result.status);
        if (advance && !result.completeDepth) depth = more(depth);
        if (advance && !result.completeProofs) rounds = more(rounds);
        yield result.status === "complete"
          ? { request, result, pinned: pin(request, result.result) }
          : { request, result };
        if (!advance) return;
      }
    })();
  }

  const api = Object.freeze({
    state,
    catalog: engine.catalog,
    show(name) {
      current(permissions());
      requireThat(Object.hasOwn(library.files, name), "Unknown package " + name);
      const source = library.files[name];
      return immutable({ name, digest: identity(source), source });
    },
    build,
    deepen,
    refresh: () => current(permissions()),
    authorize,
    mount,
    run: (record, options) => execute(authorize(record), record.receipt.image, options),
    derive: (input, dest) =>
      evaluate(
        input,
        "",
        (work) => {
          const result = implications(work, !!dest);
          if (dest) result.theory = saveTheory(work, dest, state, input, "Question");
          return result;
        },
        (work, data, grants) => question(work, data, grants, engine.table),
      ),
    space: (input, dest, where = "") =>
      evaluate(input, where, (work) => {
        space(work);
        return saveTheory(work, dest, state, input, "Space");
      }, session, false),
    query: (input, where = "", dest) => evaluate(input, where, (work) => {
      const result = describe(work, "page", !!dest);
      if (dest) result.theory = saveTheory(work, dest, state, input, "Session");
      return result;
    }),
    configurations: (input, where = "") => evaluate(input, where, configurations),
    patterns: (input, where = "") => evaluate(input, where, patterns),
    outline: (input, where = "") => evaluate(input, where, outline),
    orders: (input, where = "") => evaluate(input, where, orders),
    possible: (input, where = "") => evaluate(input, where, (work) => describe(work, "possible")),
    diagnose: (input, where = "") => evaluate(input, where, diagnose),
    plan: (input, where = "") => evaluate(input, where, (work) => choose(work)),
    index: engine.record,
    resolver: method?.record,
  });
  snapshots.set(
    api,
    immutable({
      files: library.files,
      roots,
      authority,
      framework: identity(tree(installed("framework"))),
      boundary: state.boundary,
    }),
  );
  return api;
}
