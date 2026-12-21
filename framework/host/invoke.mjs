import { constants, closeSync, fstatSync, openSync, readFileSync } from "node:fs";
import { spawn, spawnSync } from "node:child_process";
import { digest } from "./artifacts.mjs";
import { requireThat } from "./package.mjs";

function withImage(program, expected, io, launch) {
  const fd = openSync(program, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const current = fstatSync(fd);
    requireThat(current.isFile() && digest(readFileSync(fd)) === expected, "Invocation image changed");
    return launch("/proc/self/fd/3", [...io, fd]);
  } finally {
    closeSync(fd);
  }
}

export function execute(program, expected, { input, timeout, inherit = false } = {}) {
  const io = inherit ? "inherit" : "pipe";
  return withImage(program, expected, [io, io, io], (path, stdio) => {
    const start = process.hrtime.bigint();
    const result = spawnSync(path, [], {
      input, timeout, stdio, env: {}, killSignal: "SIGKILL", maxBuffer: 32 << 20,
    });
    result.elapsedNs = Number(process.hrtime.bigint() - start);
    return result;
  });
}

export function begin(program, expected) {
  return withImage(program, expected, ["pipe", "pipe", "pipe"], (path, stdio) =>
    spawn(path, [], { stdio, env: {} }),
  );
}
