import { join, resolve } from "node:path";
import { execute } from "./invoke.mjs";
import { collect, installed, workspace, text, requireThat } from "./package.mjs";
import { artifact, checkRecord, digest, hashFile, identity, temporary, tree } from "./artifacts.mjs";
import { catalog, choose, configurations, describe, diagnose, implications, orders, outline, patterns, read } from "./report.mjs";
import { nat, question, session, space } from "./session.mjs";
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

function worker(library, version, config) {
  return temporary((dir) => {
    const work = workspace(dir, library);
    const input = { nodes: [["Postings", [], [1, 0]]], steps: config };
    session(work, input, []);
    const plan = choose(work);
    const record = artifact({ version, input, plan, role: "index" }, work, dir, plan, 1);
    const program = checkRecord(record);
    const jobs = read(work, "Tasks", "jobs");
    const table = jobs.map(([name, request]) => {
      const result = execute(program, record.receipt.image, { input: Buffer.from(request), timeout: 30000 });
      requireThat(
        result.status === 0 && result.stdout.length === request.length - 1,
        "Index worker failed",
      );
      return [name, Array.from(result.stdout)];
    });
    return { record, table, catalog: catalog(work) };
  });
}

export function open({ base = installed("library"), extra = [], index = [], authority, boundary } = {}) {
  authority = authority && resolve(authority);
  boundary = boundary && resolve(boundary);
  const contract = boundary ? text(boundary) : "";
  requireThat(!boundary || contract.trim(), "Empty boundary");
  const roots = [base, ...extra].map((x) => resolve(x));
  const library = collect(roots);
  const version = snapshot(library);
  const engine = immutable(worker(library, version, structuredClone(index)));
  const state = immutable({
    version,
    boundary: digest(contract),
    engine: engine.record.receipt.image,
    steps: engine.record.receipt.key.plan.steps,
    table: identity(engine.table),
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
    requireThat(snapshot(collect(roots)) === version, "Library changed. Reopen this session.");
    checkRecord(engine.record);
    access(grants);
  }

  function evaluate(input, where, action, prepare = session) {
    const grants = permissions();
    current(grants);
    return temporary((dir) => {
      const work = workspace(dir, library);
      prepare(work, input, grants, where, engine.table, contract);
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
      }),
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
