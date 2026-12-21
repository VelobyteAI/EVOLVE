import { createHash } from "node:crypto";
import {
  chmodSync,
  copyFileSync,
  cpSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  renameSync,
  rmSync,
  statSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { compile, link } from "./link.mjs";
import { installed, requireThat, save, text, workspace } from "./package.mjs";

export const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");
export const identity = (object) => digest(JSON.stringify(object));
export const hashFile = (file) => digest(readFileSync(file));

export function tree(dir) {
  const out = {};
  for (const name of readdirSync(dir).sort()) {
    const path = join(dir, name);
    const info = lstatSync(path);
    if (info.isDirectory()) out[name] = tree(path);
    else {
      requireThat(info.isFile(), "Expected ordinary source " + path);
      out[name] = hashFile(path);
    }
  }
  return out;
}

export function temporary(action) {
  const dest = mkdtempSync(join(tmpdir(), "evolve-"));
  try {
    return action(dest);
  } finally {
    rmSync(dest, { recursive: true, force: true });
  }
}

export function cache() {
  const dir = resolve(process.env.EVOLVE_HOME || ".evolve");
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const st = lstatSync(dir);
  requireThat(
    st.isDirectory() && st.uid === process.getuid() && !(st.mode & 0o077),
    "EVOLVE_HOME must be an owner-only directory",
  );
  return dir;
}

export function checkRecord(record) {
  const { path, receipt } = record;
  const program = join(path, "program");
  requireThat(
    lstatSync(program).isFile() &&
      hashFile(program) === receipt.image &&
      identity(JSON.parse(text(join(path, "receipt.json")))) === identity(receipt) &&
      hashFile(join(path, "build-commands.txt")) === receipt.commands &&
      hashFile(join(path, "proofs.sha256")) === receipt.proofs &&
      identity(tree(join(path, "entry"))) === receipt.entry &&
      (!receipt.key.client || receipt.key.client === receipt.entry) &&
      identity(tree(join(path, "evolve"))) === receipt.source &&
      identity(tree(join(path, "parts"))) === receipt.parts &&
      identity(tree(join(path, "evidence"))) === receipt.evidence,
    "Stored artifact has changed",
  );
  requireThat(statSync(program).mode & 0o100, "Stored artifact is not executable");
  return program;
}

function load(path, key) {
  const receipt = JSON.parse(text(join(path, "receipt.json")));
  requireThat(identity(receipt.key) === key, "Wrong artifact receipt");
  const record = { path, receipt };
  checkRecord(record);
  return record;
}

function reuse(dir, dest, name) {
  const folder = join(dir, "crates");
  mkdirSync(folder, { recursive: true, mode: 0o700 });
  const parts = tree(join(dest, "parts"));
  const recipe = tree(installed("framework/toolchain"));
  const keys = new Map();
  const dependencies = ["cli", ...Object.keys(parts)];
  for (const dep of dependencies) {
    const key = identity([recipe, dep, parts[dep], dep === "cli" ? null : parts.laws]);
    const file = join(folder, key);
    keys.set(dep, file);
    if (!existsSync(file)) continue;
    const pointer = JSON.parse(text(file));
    requireThat(/^[a-f0-9]{64}$/.test(pointer.artifact) && pointer.key === key, "Invalid crate reference");
    const base = join(dir, pointer.artifact);
    if (!existsSync(base)) continue;
    const source = join(base, "evidence", dep);
    const receipt = JSON.parse(text(join(base, "receipt.json")));
    requireThat(
      identity(receipt.key) === pointer.artifact && receipt.crates[dep] === key &&
        (dep === "cli" || identity(tree(join(base, "parts", dep))) === identity(parts[dep])) &&
        (dep === "cli" || identity(tree(join(base, "parts/laws"))) === identity(parts.laws)) &&
        identity(tree(source)) === pointer.content,
      "Stored crate has changed",
    );
    cpSync(source, join(dest, "reuse", dep), { recursive: true });
  }
  return {
    crates: Object.fromEntries([...keys].map(([dep, file]) => [dep, file.slice(-64)])),
    publish() {
      for (const [dep, file] of keys) {
        if (existsSync(file)) continue;
        const pointer = { key: file.slice(-64), artifact: name, content: identity(tree(join(dest, "evidence", dep))) };
        const stage = mkdtempSync(join(dir, ".crate-"));
        try {
          save(join(stage, "ref"), JSON.stringify(pointer));
          renameSync(join(stage, "ref"), file);
        } finally {
          rmSync(stage, { recursive: true, force: true });
        }
      }
    },
  };
}

export function artifact(key, work, dest, plan, output) {
  const dir = cache();
  const name = identity(key);
  const path = join(dir, name);
  if (!existsSync(path)) {
    if (key.role === "index") temporary((dir) => workspace(dir, work.library, true));
    link(work, dest, plan, output, key.role === "index");
    const units = reuse(dir, dest, name);
    compile(dest);
    const stage = mkdtempSync(join(dir, ".stage-"));
    try {
      cpSync(join(dest, "evolve"), join(stage, "evolve"), { recursive: true });
      cpSync(join(dest, "parts"), join(stage, "parts"), { recursive: true });
      cpSync(join(dest, "entry"), join(stage, "entry"), { recursive: true });
      cpSync(join(dest, "evidence"), join(stage, "evidence"), { recursive: true });
      for (const file of ["program", "proofs.sha256", "build-commands.txt"]) {
        copyFileSync(join(dest, file), join(stage, file));
      }
      chmodSync(join(stage, "program"), 0o500);
      const receipt = {
        key,
        crates: units.crates,
        image: hashFile(join(stage, "program")),
        commands: hashFile(join(stage, "build-commands.txt")),
        proofs: hashFile(join(stage, "proofs.sha256")),
        entry: identity(tree(join(stage, "entry"))),
        source: identity(tree(join(stage, "evolve"))),
        parts: identity(tree(join(stage, "parts"))),
        evidence: identity(tree(join(stage, "evidence"))),
      };
      save(join(stage, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
      try {
        renameSync(stage, path);
        units.publish();
      } catch (error) {
        if (!["ENOTEMPTY", "EEXIST"].includes(error.code)) throw error;
      }
    } finally {
      rmSync(stage, { recursive: true, force: true });
    }
  }
  return load(path, name);
}
