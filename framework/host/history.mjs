import { execFileSync } from "node:child_process";
import { identity } from "./artifacts.mjs";
import { requireThat } from "./package.mjs";

const hash = (s) => typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
const name = (s) => typeof s === "string" && /^[A-Za-z][A-Za-z0-9]*$/.test(s);
const marker = "EVOLVE benchmark ";
const addition = "EVOLVE admission ";

function valid(row) {
  return Object.keys(row).length === 13 &&
    [row.objective, row.setting, row.input, row.output, row.base, row.candidate, row.samples].every(hash) &&
    row.base !== row.candidate && [row.profile, row.baseline, row.implementation].every(name) &&
    Number.isSafeInteger(row.beforeNs) && Number.isSafeInteger(row.afterNs) &&
    row.beforeNs > row.afterNs && row.afterNs > 0 && Number.isSafeInteger(row.pairs) && row.pairs >= 3;
}

export function benchmark(measured) {
  const { profile, objective, setting, input, output, baseline, implementation, base, candidate, beforeNs, afterNs } = measured;
  const row = { profile, objective, setting, input, output, baseline, implementation, base, candidate,
    beforeNs, afterNs, pairs: measured.old.length, samples: identity([measured.old, measured.fresh]) };
  requireThat(measured.passed === true && valid(row) && measured.fresh.length === row.pairs,
    "Missing measurements from the protected comparison");
  return row;
}

export function message(receipt) {
  const note = "EVOLVE proof receipt " + identity(receipt);
  requireThat(receipt.benchmarks.every(valid), "Invalid comparison");
  return note + "\n\n" + (receipt.benchmarks.length ? marker : addition) + JSON.stringify(receipt);
}

export function history(dir = ".") {
  const log = execFileSync("git", [
    "--no-replace-objects", "-C", dir, "log", "-z", "--first-parent", "--reverse",
    "--format=%H%x00%T%x00%P%x00%B", "--fixed-strings", "--grep=" + marker, "--grep=" + addition, "HEAD",
  ], { encoding: "utf8", maxBuffer: 64 << 20 }).split("\0");
  const series = new Map();
  const admissions = [];
  const skipped = [];
  while (log.length > 1) {
    const [commit, tree, parent, body] = log.splice(0, 4);
    try {
      const line = body.split("\n").find((s) => s.startsWith(marker) || s.startsWith(addition));
      const receipt = JSON.parse(line.slice(line.startsWith(marker) ? marker.length : addition.length));
      requireThat(body.includes(message(receipt)) && receipt.tree === tree && receipt.parent === parent &&
        hash(receipt.evidence), "Mismatched receipt");
      if (receipt.ticket || !receipt.benchmarks.length) {
        const { verification, ...fields } = receipt;
        requireThat(verification === identity(fields) && receipt.ticket.base === parent &&
          [receipt.proof, receipt.worker, receipt.candidate, receipt.prior, receipt.installation,
            receipt.artifacts, receipt.changes, receipt.files].every(hash), "Incomplete admission");
        admissions.push({ commit, receipt });
      }
      for (const row of receipt.benchmarks) {
        const group = identity([row.objective, row.setting, row.input, row.output, row.base]);
        if (!series.has(group)) series.set(group, []);
        series.get(group).push({ commit, tree, evidence: receipt.evidence, ...row });
      }
    } catch {
      skipped.push(commit);
    }
  }
  return { scope: "recorded first-parent repository admissions and benchmarks", authenticated: false, admissions,
    comparable: Object.fromEntries(series), skipped };
}
