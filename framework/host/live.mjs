import { identity } from "./artifacts.mjs";
import { requireThat } from "./package.mjs";
import { extendsSnapshot } from "./engine.mjs";
import { begin } from "./invoke.mjs";

const aggregates = new WeakMap();

export function summary(deployment, engine) {
  const instance = aggregates.get(deployment);
  requireThat(instance && instance.engine === engine, "Private measurements are disabled for this installation");
  return instance.read();
}

export function deployment(engine, root, { observe, collect = false } = {}) {
  const caller = structuredClone(root);
  if (caller.settings?.length) caller.fixed = Object.fromEntries(engine.plan(caller).settings.entries());
  const prepared = new WeakMap();
  let active;
  let epoch = 0;
  let sequence = 0;
  const counts = { started: 0, finished: 0, failed: 0, holders: 0, observerErrors: 0 };

  function event(type, token, generation, details) {
    if (!observe) return;
    const row = Object.freeze({ type, generation, id: token.id, image: token.image, ...details });
    queueMicrotask(() => {
      Promise.resolve().then(() => observe(row)).catch(() => counts.observerErrors++);
    });
  }

  function prepare(steps, where = "", installation = engine) {
    requireThat(extendsSnapshot(engine, installation), "Caller installation changed");
    const record = installation.build({ ...caller, steps }, where, undefined, engine);
    const token = Object.freeze({ id: identity(record.receipt), image: record.receipt.image });
    prepared.set(token, { mount: installation.mount(record), holders: 0, elapsed: 0n, successes: 0n });
    event("prepared", token, epoch);
    return token;
  }

  function activate(token, expected) {
    requireThat(prepared.has(token), "Selection belongs to another caller");
    requireThat(expected === epoch, "Serving generation changed");
    prepared.get(token).mount.check();
    active = token;
    event("activated", token, ++epoch);
    return epoch;
  }

  function retire(token) {
    requireThat(prepared.has(token) && token !== active, "Unknown or active implementation");
    requireThat(prepared.get(token).holders === 0, "Outstanding work");
    prepared.delete(token);
    event("retired", token, epoch);
  }

  function acquire(state) {
    requireThat(active, "No active implementation");
    const token = active;
    const selection = prepared.get(token);
    selection.mount.check();
    const generation = epoch;
    let holders = 0;
    function retain() {
      holders++;
      selection.holders++;
      counts.holders++;
      let open = true;
      function check() {
        requireThat(open, "Lease already released");
      }
      return Object.freeze({
        state,
        generation,
        token,
        retain() {
          check();
          return retain();
        },
        start() {
          check();
          const program = selection.mount.check();
          const request = ++sequence;
          const start = process.hrtime.bigint();
          const child = begin(program, token.image);
          const completion = retain();
          counts.started++;
          event("started", token, generation, { request });
          child.once("close", (code, signal) => {
            const elapsedNs = Number(process.hrtime.bigint() - start);
            completion.release();
            counts.finished++;
            if (code !== 0) counts.failed++;
            if (collect && code === 0) {
              selection.elapsed += BigInt(elapsedNs);
              selection.successes++;
            }
            event("finished", token, generation, { request, code, signal, elapsedNs });
          });
          return child;
        },
        release() {
          check();
          open = false;
          holders--;
          selection.holders--;
          counts.holders--;
        },
        outstanding() {
          return holders;
        },
      });
    }
    return retain();
  }

  const operator = Object.freeze({
    prepare, activate, acquire, retire, generation: () => epoch,
    diagnostics: () => ({ ...counts, generation: epoch, active: active?.id }),
  });
  if (collect) aggregates.set(operator, {
    engine,
    read() {
      const selected = prepared.get(active);
      requireThat(selected?.successes > 0n, "No completed successful measurement");
      selected.mount.check();
      return { statistic: "successful-process-mean-ns", value: String(selected.elapsed / selected.successes) };
    },
  });
  return operator;
}
