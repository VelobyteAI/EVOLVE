import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { identity, temporary } from "../host/artifacts.mjs";
import { requireThat } from "../host/package.mjs";
import { route, stage } from "./transition.mjs";
import { sandbox } from "./sandbox.mjs";

export function preview(repo, base, head, deadline) {
  const change = route(repo, base, head);
  requireThat(change.lane === "library", "Not an ordinary addition");
  return temporary((dir) => {
    const candidate = join(dir, "candidate");
    const files = stage(repo, change, candidate);
    const trusted = join(dir, "base");
    mkdirSync(trusted);
    const input = execFileSync("git",
      ["--no-replace-objects", "-C", repo, "archive", "--format=tar", base, "framework", "library"],
      { maxBuffer: 64 << 20 });
    execFileSync("tar", ["-xf", "-", "-C", trusted], { input });
    const evidence = sandbox(candidate, dir, deadline, trusted);
    return { base, head, files, tree: change.target, verification: identity(evidence) };
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  console.log(preview(".", process.env.BASE, process.env.HEAD, Date.now() + 600000));
