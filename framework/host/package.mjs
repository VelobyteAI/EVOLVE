import { mkdirSync, lstatSync, readFileSync, writeFileSync, readdirSync, cpSync } from "node:fs";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const home = fileURLToPath(new URL("../..", import.meta.url));
export const installed = (...parts) => join(home, ...parts);

export function requireThat(value, message) {
  if (!value) throw new Error(message);
}

export function invoke(command, args, cwd, env = {}) {
  const job = spawnSync(command, args, {
    cwd,
    encoding: "utf8",
    env: { ...process.env, ...env },
    maxBuffer: 64 << 20,
  });
  if (job.error) throw job.error;
  if (job.status !== 0) {
    throw new Error(`${command} failed (${job.signal || job.status})\n${job.stderr}${job.stdout}`);
  }
  return job.stdout;
}

export const text = (file) => readFileSync(file, "utf8");
export const save = (file, source) => writeFileSync(file, source, { flag: "wx" });
export const list = (xs) => (xs.length ? "[ " + xs.join(", ") + " ]" : "[]");
export const id = (name) => BigInt("0x" + Buffer.from(name).toString("hex")).toString();

function regular(path) {
  const stat = lstatSync(path);
  requireThat(stat.isFile() && stat.nlink === 1, "Expected regular source file " + path);
  return stat;
}

export function collect(roots) {
  const contributions = new Map();
  for (const root of roots) {
    requireThat(lstatSync(root).isDirectory(), "Expected a library directory");
    for (const name of readdirSync(root).sort()) {
      const dir = join(root, name);
      requireThat(
        /^[A-Z][a-zA-Z0-9]{0,47}$/.test(name) && lstatSync(dir).isDirectory(),
        "Invalid package " + name,
      );
      const files = {};
      for (const leaf of readdirSync(dir).sort()) {
        const path = join(dir, leaf);
        requireThat(
          /^(operation\.antt|property\.antt|rule\.antt|proof\.antt|body\.rt|accept\.rt|proofs\.antt|invariants\.antt|gain\.antt|requires\.antt|speed\.json)$/.test(
            leaf,
          ),
          "Unknown package file " + path,
        );
        regular(path);
        const src = text(path);
        requireThat(
          src.trim() && !/[\u0000-\u0008\u000b-\u001f\u007f\u202a-\u202e\u2066-\u2069\ufffd]/u.test(src),
          "Invalid source " + path,
        );
        files[leaf.split(".")[0]] = src;
      }
      requireThat(
        files.operation || files.property || files.rule,
        name + " needs an operation, property or rule",
      );
      requireThat(!files.operation || !files.property, name + " has two meanings");
      requireThat(!!files.rule === !!files.proof, name + " needs both rule and proof");
      requireThat(!(files.body || files.accept) || files.operation, name + " has no law");
      requireThat(
        !files.speed || (files.body && files.rule),
        "Measured contributions need a body and a rule",
      );
      requireThat(files.body || !files.requires, name + " needs a body to require input guarantees");
      requireThat(
        files.body || files.accept || !(files.proofs || files.invariants),
        name + " has no code",
      );
      if (contributions.has(name)) {
        requireThat(
          JSON.stringify(contributions.get(name)) === JSON.stringify(files),
          "Conflicting package " + name,
        );
      }
      contributions.set(name, files);
    }
  }
  const names = [...contributions.keys()].sort();
  return {
    names,
    files: Object.fromEntries(names.map((n) => [n, contributions.get(n)])),
    operations: names.filter((n) => contributions.get(n).operation || contributions.get(n).property),
    rules: names.filter((n) => contributions.get(n).rule),
    executable: names.filter((n) => contributions.get(n).body),
    validators: names.filter((n) => contributions.get(n).accept),
  };
}

export function workspace(parent, library, declarationsOnly = false) {
  const root = join(parent, "logic");
  const src = join(root, "src");
  const specs = join(src, "evolve/specs");
  const laws = join(src, "laws/specs");
  const lib = join(process.env.EVOLVE_SOURCE, "antt/lib");
  mkdirSync(specs, { recursive: true });
  save(
    join(root, "antt-project.json"),
    JSON.stringify({
      name: "Rattle",
      mounts: { std: lib, native: join(lib, "native") },
      "native-extensions": ["nat"],
    }),
  );
  save(join(src, "Lib.antt"), "pub mod laws\npub mod evolve\n");
  save(join(src, "evolve/Lib.antt"), "pub mod specs\n");
  save(join(specs, "Lib.antt"), "");
  cpSync(installed("framework/kernel"), laws, { recursive: true });
  save(join(src, "laws/Lib.antt"), "pub mod specs\n");
  const { names, files, operations, rules } = library;
  function module(name, source, directory = specs) {
    save(join(directory, name + ".antt"), source);
    writeFileSync(join(directory, "Lib.antt"), "pub mod " + name + "\n", { flag: "a" });
  }
  const keys = (items) =>
    "from Prim.Native.Nat use ℕ\n" +
    items.map((name) => `abbrev pub ${name} : ℕ\n${name} = ${id(name)}\n`).join("\n");
  module("Keys", keys(names));
  module("Symbols", keys(operations), laws);
  for (const n of operations) module("Op" + n, files[n].operation || files[n].property, laws);
  const guarded = operations.filter((n) => files[n].requires);
  for (const n of guarded) module("Pre" + n, files[n].requires, laws);
  for (const n of rules) module("Rule" + n, files[n].rule);
  if (declarationsOnly) return invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], root);
  const rank = (n) => (files[n].property ? "suc Op" + n + ".level" : "0");
  const meaning = (n) => files[n].property
    ? `property Op${n}.level Op${n}.references Op${n}.law`
    : `base Op${n}.law`;
  const accepts = (n) => files[n].property
    ? `λ args. Op${n}.accepts args && every (layer definitions (Op${n}.level + 1)).defined (Op${n}.references args)`
    : `Op${n}.accepts`;
  const entries = rules.map((n) => `record { id = ${id(n)}; rule = Rule${n}.rule }`);
  const ops = operations.map(
    (n) => `record {
        key = ${id(n)}; arity = Op${n}.arity; accepts = ${accepts(n)};
        references = (definitions.get ${id(n)}).uses;
        requires = ${files[n].requires ? "Pre" + n + ".needs" : "λ _. []"};
        executable = ${!!files[n].body}; decidable = ${!!files[n].accept}; rights = Op${n}.rights
    }`,
  );
  const modules = (ns, crate = "evolve") => ns.map((n) => `use Rattle.${crate}.specs.${n} as ${n}`).join("\n");
  const meanings = modules(operations.map((n) => "Op" + n), "laws");
  function view(keys) {
    const dispatch = (field, fallback) =>
      keys.reduceRight(
        (rest, n) => `cond (eqb key ${id(n)}) (${field(n)}) (\n        ${rest})`,
        fallback,
      );
    return `from Rattle.laws.specs.Model use World
from Rattle.laws.specs.Hierarchy use Definitions, layer, base, property, blank, signed
from Rattle.laws.specs.Network use high
from Prim.Native.Nat use ℕ, suc
from native.Bool use eqb
from std.Bool use cond
from std.List use [], ◌∷◌
${modules(keys.map((n) => "Op" + n), "laws")}

abbrev pub definitions : Definitions
definitions = record {
    keys = ${list(keys.map(id))};
    get = λ key. ${dispatch(meaning, "blank")}
}

abbrev pub height : ℕ
height = suc (high ${list(keys.map(rank))})

abbrev pub world : World
world = signed (layer definitions height)`;
  }
  module("Meanings", view(operations), laws);
  module(
    "Catalog",
    `pub from Rattle.laws.specs.Meanings use world, height, definitions
from Rattle.laws.specs.Model use Library
${operations.some((n) => files[n].property) ? `from Rattle.laws.specs.Cut use every
from Rattle.laws.specs.Hierarchy use layer
from Prim.Native.Nat use ◌+◌
from std.Bool use ◌&&◌` : ""}
from std.Bool use true, false
from std.List use [], ◌∷◌
${meanings}
${modules(guarded.map((n) => "Pre" + n), "laws")}
${modules(rules.map((n) => "Rule" + n))}

abbrev pub library : Library
library = record { operations = ${list(ops)}; rules = ${list(entries)} }`,
  );
  for (const n of rules) module("Proof" + n, files[n].proof);
  module(
    "Tasks",
    `from Rattle.laws.specs.Index use tasks
from Rattle.evolve.specs.Catalog use library
from Rattle.laws.specs.Report use Data, k, array, nums
from std.List use [], ◌∷◌, map

abbrev pub jobs : Data
jobs = array (map (λ p. array [ k p.0, nums p.1 ]) (tasks library))`,
  );
  module(
    "Checked",
    `from Rattle.laws.specs.Model use Verified
from Rattle.evolve.specs.Catalog use world, library
from Rattle.laws.specs.Meanings use definitions, height
from Rattle.laws.specs.Hierarchy use layer
from Rattle.laws.specs.Shape use aligned
from std.Path use refl, ◌≡◌
from std.Bool use true, false
${modules(rules.map((n) => "Proof" + n))}

pub reserved : (layer definitions height).defined 0 ≡ false
reserved = refl

pub wellFormed : aligned library ≡ true
wellFormed = refl

pub checked : Verified world library.rules
checked = ${rules.reduceRight((t, n) => "(Proof" + n + ".sound, " + t + ")", "tt")}`,
  );
  return { root, specs, laws, module, library, view };
}

export function normalize(work, file, name) {
  return invoke(
    process.env.ANTT,
    ["nf", "--whole", "-j", "4", "src/evolve/specs/" + file + ".antt", name],
    work.root,
    { ANTT_CACHE_DIR: join(work.root, "cache") },
  );
}
