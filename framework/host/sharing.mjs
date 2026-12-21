import { contribution } from "./admit.mjs";
import { identity } from "./artifacts.mjs";
import { sources } from "./engine.mjs";
import { summary } from "./live.mjs";
import { requireThat } from "./package.mjs";

export function sharing(engine, { forward, report } = {}) {
  const grants = new WeakMap();
  const base = identity(sources(engine).files);

  function consent(action, destination, subject, read) {
    requireThat(typeof destination === "string" && destination.trim() === destination && destination,
      "Choose an explicit destination");
    engine.refresh();
    const payload = read();
    const grant = Object.freeze({ action, destination, subject, digest: identity(payload) });
    grants.set(grant, read);
    return grant;
  }

  function deliver(action, transport, grant, destination) {
    const read = grants.get(grant);
    requireThat(read && grant.action === action && grant.destination === destination,
      "No current consent for this instance, purpose and destination");
    requireThat(typeof transport === "function", "No transport installed");
    engine.refresh();
    const payload = read();
    requireThat(identity(payload) === grant.digest, "The approved payload has changed");
    grants.delete(grant);
    return transport(destination, payload);
  }

  return Object.freeze({
    allowForward(destination, verification, subject) {
      return consent("contribution", destination, subject, () => {
        const proposal = contribution(verification);
        requireThat(verification.base === base && subject === proposal.subject,
          "The approved contribution or base differs");
        return proposal;
      });
    },
    allowReport(destination, operator) {
      return consent("measurement", destination, operator.diagnostics().active, () => {
        const value = summary(operator, engine);
        return { implementation: operator.diagnostics().active, ...value };
      });
    },
    forward: (grant, destination) => deliver("contribution", forward, grant, destination),
    report: (grant, destination) => deliver("measurement", report, grant, destination),
    revoke: (grant) => grants.delete(grant),
  });
}
