import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import { open, pin } from "./engine.mjs";
import { pack, restore } from "./bundle.mjs";
import { verify } from "./admit.mjs";
import { linkClient } from "./client.mjs";
import { text, requireThat } from "./package.mjs";

function main() {
  const { positionals, values } = parseArgs({
    allowPositionals: true,
    options: {
      library: { type: "string", multiple: true },
      grants: { type: "string" },
      index: { type: "string" },
      boundary: { type: "string" },
      where: { type: "string" },
      help: { type: "boolean" },
      to: { type: "string" },
      digest: { type: "string" },
      client: { type: "string" },
    },
  });
  const [command, file] = positionals;
  if (values.help || !command) {
    console.log(
      "Usage: evolve check | list | verify PACKAGE_DIR | patterns|query|possible|diagnose|plan|pin|build|run GRAPH.json | pack GRAPH.json --to DIR | restore DIR --digest SHA256",
    );
    console.log("       evolve link GRAPH.json --client CRATE --to DIR");
    console.log("       evolve derive QUESTION.json [--to DIR] | space GRAPH.json --to DIR");
    console.log(
      "Options: --library DIR (repeatable), --index STEPS.json, --grants FILE, --boundary FILE.antt, --where FILE.antt",
    );
    return;
  }
  const questions = ["patterns", "query", "possible", "diagnose", "plan"];
  const graphCommands = ["space", ...questions, "pin", "pack", "build", "run", "link"];
  requireThat(
    ["check", "list", "verify", "derive", "restore", ...graphCommands].includes(command),
    "Unknown command",
  );
  requireThat(
    positionals.length === (["list", "check"].includes(command) ? 1 : 2),
    "Wrong number of arguments",
  );
  const uses = {
    library: ["check", "list", "verify", "derive", ...graphCommands],
    grants: ["derive", "restore", ...graphCommands],
    boundary: graphCommands,
    where: graphCommands,
    index: ["check", "list", "derive", ...graphCommands],
    client: ["link", "run", "build", "pack"],
    to: ["pack", "link", "derive", "space"],
    digest: ["restore"],
  };
  for (const [name, value] of Object.entries(values)) {
    requireThat(uses[name]?.includes(command), "Unsupported --" + name + " for " + command);
    requireThat(
      [value].flat().every((v) => v.trim()),
      "Empty --" + name,
    );
  }
  const proposal = command === "verify" && resolve(file);
  const archive = command === "restore" && resolve(file);
  requireThat(!["space", "pack", "link"].includes(command) || values.to, "Provide --to DIR");
  requireThat(command !== "link" || values.client, "Provide --client CRATE");
  const dest = values.to && resolve(values.to);
  const client = values.client && resolve(values.client);
  const input = !proposal && !archive && file && JSON.parse(text(file));
  const where = values.where && text(values.where);
  requireThat(!values.where || where.trim(), "Empty restriction");
  const index = values.index && JSON.parse(text(values.index));
  const extra = values.library?.map((p) => resolve(p)) ?? [];
  const authority = values.grants && resolve(values.grants);
  const boundary = values.boundary && resolve(values.boundary);
  process.chdir(fileURLToPath(new URL("../..", import.meta.url)));
  const print = (data) => console.log(JSON.stringify(data, null, 2));
  if (archive) return print(restore(archive, values.digest, authority));
  if (proposal) return print(verify(proposal, extra));
  const engine = open({ extra, index, authority, boundary });
  if (command === "check") return print({ state: engine.state, index: engine.index.path });
  if (command === "list") return print(engine.catalog);
  if (command === "derive") return print(engine.derive(input, dest));
  if (command === "space") return print(engine.space(input, dest, where));
  if (command === "pin") return print(pin(input, engine.plan(input, where)));
  if (questions.includes(command)) return print(engine[command](input, where));
  const record = engine.build(
    input,
    where,
    command === "link" && input.interface !== "component" ? undefined : client,
  );
  if (command === "link") return print(linkClient(engine, record, client, dest));
  if (dest) return print(pack(engine, record, dest));
  if (command === "build") return print(record);
  const job = spawnSync(engine.authorize(record), [], { stdio: "inherit", env: {} });
  if (job.error) throw job.error;
  if (job.status === 2) {
    console.error("Input does not satisfy the caller's declared requirements.");
    process.exitCode = 2;
    return;
  }
  requireThat(job.status === 0, "Execution failed: " + (job.signal || job.status));
}
try {
  main();
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
