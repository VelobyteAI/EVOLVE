import { spawnSync } from "node:child_process";
import { mkdirSync, realpathSync } from "node:fs";
import { join } from "node:path";
import { collect, requireThat } from "../host/package.mjs";
import { identity } from "../host/artifacts.mjs";

export function confirm(base, proposal, report) {
  const root = join(base, "library");
  const prior = collect([root]);
  const added = collect([proposal]);
  const merged = collect([root, proposal]);
  const expected = added.names.filter((name) => added.files[name].speed);
  requireThat(added.names.length > 0 && merged.names.length === prior.names.length + added.names.length &&
    report.base === identity(prior.files) && report.candidate === identity(merged.files) &&
    identity(report.added) === identity(added.names), "Verification did not cover this submission");
  requireThat(/^[0-9a-f]{64}$/.test(report.proof), "Missing admission proof");
  requireThat(report.receipt.key.role === "index" && report.receipt.key.version === report.state.version &&
    report.state.engine === report.receipt.image && /^[0-9a-f]{64}$/.test(report.state.engine),
    "Missing verified program");
  requireThat(identity(report.measurements.map((m) => m.implementation)) === identity(expected) &&
    report.measurements.every((m) => m.passed === true), "Missing protected measurements");
  return report;
}

export function sandbox(proposal, work, deadline, base = ".") {
  const timeout = deadline - Date.now();
  requireThat(timeout > 0 && timeout <= 600000, "Expired verification");
  const dir = join(work, "scratch");
  mkdirSync(dir, { mode: 0o700 });
  const bind = (file, where) => ["--ro-bind", realpathSync(file), where];
  const args = [
    "--unshare-all",
    "--die-with-parent",
    "--new-session",
    "--cap-drop",
    "ALL",
    "--clearenv",
    ...bind("/usr", "/usr"),
    "--symlink",
    "usr/bin",
    "/bin",
    "--symlink",
    "usr/lib",
    "/lib",
    "--symlink",
    "usr/lib64",
    "/lib64",
    "--proc",
    "/proc",
    "--dev",
    "/dev",
    "--dir",
    "/tools",
    ...bind(process.execPath, "/tools/node"),
    ...bind(process.env.ANTT, "/tools/antt"),
    ...bind(process.env.EVOLVE_SDK_DIR, "/sdk"),
    ...bind(process.env.EVOLVE_SOURCE, "/source"),
    "--dir",
    "/app",
    ...bind(join(base, "framework"), "/app/framework"),
    ...bind(join(base, "library"), "/app/library"),
    ...bind(proposal, "/candidate"),
    "--bind",
    dir,
    "/tmp",
    "--chdir",
    "/app",
    "--setenv",
    "PATH",
    "/tools:/usr/bin:/bin",
    "--setenv",
    "HOME",
    "/tmp",
    "--setenv",
    "TMPDIR",
    "/tmp",
    "--setenv",
    "EVOLVE_HOME",
    "/tmp/cache",
    "--setenv",
    "EVOLVE_SOURCE",
    "/source",
    "--setenv",
    "ANTT",
    "/tools/antt",
    "--setenv",
    "EVOLVE_SDK_DIR",
    "/sdk",
    "--",
    "/tools/node",
    "framework/host/cli.mjs",
    "verify",
    "/candidate",
  ];
  const result = spawnSync(process.env.EVOLVE_BWRAP || "/usr/bin/bwrap", args, {
    env: { PATH: "/usr/bin:/bin" },
    timeout,
    killSignal: "SIGKILL",
    encoding: "utf8",
    maxBuffer: 8 << 20,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    const reason = result.stderr.slice(-4096).replaceAll("::", "∷");
    throw new Error("Isolated verification declined\n" + reason);
  }
  return confirm(base, proposal, JSON.parse(result.stdout));
}
