import { cpSync, existsSync, mkdirSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { spawnSync } from "node:child_process";
import { identity, tree } from "./artifacts.mjs";
import { sources, open, pin } from "./engine.mjs";
import { requireThat, save, text } from "./package.mjs";

function provenance(dir) {
  const git = (args) => {
    const result = spawnSync("git", ["--no-optional-locks", "-C", dir, ...args], { encoding: "utf8" });
    return result.status === 0 ? result.stdout.trim() : null;
  };
  const commit = git(["rev-parse", "--verify", "HEAD"]);
  return {
    commit,
    tree: git(["rev-parse", "HEAD^{tree}"]),
    clean: commit !== null && git(["status", "--porcelain", "--", "."]) === "",
  };
}

function manifest(dir) {
  return identity(tree(dir));
}

export function pack(engine, record, dest) {
  engine.authorize(record);
  requireThat(!existsSync(dest), "Choose a new destination");
  const stage = mkdtempSync(join(dirname(dest), ".evolve-pack-"));
  try {
    const packages = sources(engine);
    const { input, plan } = record.receipt.key;
    const meta = {
      schema: 1,
      input,
      selected: pin(input, plan),
      index: engine.index.receipt.key.input.steps,
      framework: manifest("framework"),
      sources: packages.roots.map(provenance),
    };
    save(join(stage, "manifest.json"), JSON.stringify(meta, null, 2) + "\n");
    cpSync("framework", join(stage, "framework"), { recursive: true });
    for (const file of ["evolve", "NOTICE.md", "LICENSE.md"]) cpSync(file, join(stage, file));
    for (const [name, files] of Object.entries(packages.files)) {
      const out = join(stage, "library", name);
      mkdirSync(out, { recursive: true });
      for (const [part, source] of Object.entries(files)) {
        save(
          join(
            out,
            part + (["body", "accept"].includes(part) ? ".rt" : part === "speed" ? ".json" : ".antt"),
          ),
          source,
        );
      }
    }
    cpSync(record.path, join(stage, "result"), { recursive: true });
    cpSync(engine.index.path, join(stage, "index"), { recursive: true });
    engine.authorize(record);
    const digest = manifest(stage);
    requireThat(!existsSync(dest), "Destination changed");
    renameSync(stage, dest);
    return { digest, path: dest, image: record.receipt.image };
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
}

export function restore(dir, digest, authority) {
  requireThat(
    typeof digest === "string" && /^[0-9a-f]{64}$/.test(digest) && manifest(dir) === digest,
    "Bundle digest mismatch",
  );
  const meta = JSON.parse(text(join(dir, "manifest.json")));
  requireThat(
    meta.schema === 1 && meta.framework === manifest("framework"),
    "Use the corresponding reviewed framework",
  );
  const expected = JSON.parse(text(join(dir, "result/receipt.json")));
  const source = join(dir, "result/evolve/specs/Boundary.antt");
  const restriction = join(dir, "result/evolve/specs/Restriction.antt");
  const engine = open({
    base: join(dir, "library"),
    index: meta.index,
    authority,
    boundary: existsSync(source) ? source : undefined,
  });
  const client = expected.key.client ? join(dir, "result/entry") : undefined;
  const current = authority ? JSON.parse(text(authority)) : [];
  const request = identity(current) === identity(expected.key.grants) ? meta.input : meta.selected;
  const record = engine.build(request, existsSync(restriction) ? text(restriction) : "", client);
  requireThat(
    record.receipt.image === expected.image &&
      record.receipt.entry === expected.entry &&
      identity(pin(meta.input, record.receipt.key.plan)) === identity(meta.selected) &&
      identity(record.receipt.key.plan.schedule) === identity(expected.key.plan.schedule),
    "The archived choice was not reproduced",
  );
  engine.authorize(record);
  requireThat(manifest(dir) === digest, "Bundle changed during restoration");
  return record;
}
