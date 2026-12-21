import { pin } from "./engine.mjs";
import { requireThat } from "./package.mjs";

function absent(left, right) {
  const keys = new Set(right.map((item) => JSON.stringify(item)));
  return left.filter((item) => !keys.has(JSON.stringify(item)));
}

export function difference(previous, current) {
  const change = (a, b) => ({ added: absent(b, a), removed: absent(a, b) });
  const across = (page, field) => page.alternatives.flatMap((p) =>
    p[field].map((item) => ({ steps: p.steps, item })),
  );
  return {
    paths: change(previous.alternatives.map((p) => p.nodes), current.alternatives.map((p) => p.nodes)),
    choices: change(across(previous, "options"), across(current, "options")),
    facts: change(across(previous, "known"), across(current, "known")),
    failures: change(previous.blocked, current.blocked),
  };
}

export function explore(engine, input, where = "") {
  function branch(data, parent) {
    const query = () => engine.query(data, where);
    const update = (patch) => branch({ ...data, ...structuredClone(patch) }, api);
    const api = Object.freeze({
      input: () => structuredClone(data),
      query,
      configurations: () => engine.configurations(data, where),
      set(slot, value) {
        requireThat(Number.isSafeInteger(slot) && data.settings?.[slot], "Missing caller setting");
        const fixed = data.fixed ?? {};
        requireThat(!Object.hasOwn(fixed, slot) || fixed[slot] === value, "Conflicting caller setting");
        return update({ fixed: { ...fixed, [slot]: value } });
      },
      patterns: () => engine.patterns(data, where),
      outline: () => engine.outline(data, where),
      orders: () => engine.orders(data, where),
      order: (order) => update({ order }),
      diagnose: () => engine.diagnose(data, where),
      deepen: () => engine.deepen(data, where),
      plan: () => engine.plan(data, where),
      pin: () => pin(data, engine.plan(data, where)),
      build: (client) => engine.build(data, where, client),
      select(...requests) {
        requireThat(data.parameters === undefined, "Reopen an exact point with pin first");
        return update({ steps: [...(data.steps ?? []), ...requests] });
      },
      lock(step, slot, value) {
        const steps = structuredClone(data.steps);
        requireThat(Number.isSafeInteger(step) && steps?.[step], "Missing step");
        const lock = steps[step].lock ?? {};
        requireThat(!Object.hasOwn(lock, slot) || lock[slot] === value, "Conflicting lock");
        steps[step].lock = { ...lock, [slot]: value };
        return update({ steps });
      },
      restrict(...constraints) {
        return update({ constraints: [...(data.constraints ?? []), ...constraints] });
      },
      focus: (ask) => update({ ask }),
      at: (parameters) => update({ parameters }),
      changes: (previous = parent) => difference(previous.query(), query()),
      undo: () => parent,
    });
    return api;
  }
  return branch(structuredClone(input), null);
}
