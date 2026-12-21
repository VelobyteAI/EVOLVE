import { cpSync, existsSync, mkdirSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { hashFile, identity, temporary, tree } from "./artifacts.mjs";
import { installed, invoke, requireThat, save } from "./package.mjs";
import { execute } from "./invoke.mjs";

export function prepareClient(client, entry) {
  mkdirSync(entry);
  for (const part of ["src", "specs", "proofs"]) {
    const folder = join(client, part);
    if (!existsSync(folder)) continue;
    tree(folder);
    cpSync(folder, join(entry, part), { recursive: true });
  }
  if (!existsSync(join(entry, "proofs"))) {
    mkdirSync(join(entry, "proofs"));
    cpSync(installed("framework/toolchain/Entry.antt"), join(entry, "proofs/Lib.antt"));
  }
  return identity(tree(entry));
}

export function linkClient(engine, record, client, dest) {
  dest = resolve(dest);
  requireThat(!existsSync(dest), "Choose a fresh destination for the linked program");
  const staged = mkdtempSync(join(dirname(dest), ".evolve-client-"));
  function install(info) {
    const contents = identity(tree(staged));
    const program = join(dest, "program");
    engine.authorize(record);
    renameSync(staged, dest);
    return Object.freeze({
      program, ...info,
      run(options) {
        requireThat(identity(tree(dest)) === contents, "Linked evidence or executable changed");
        engine.authorize(record);
        return execute(program, info.image, options);
      },
    });
  }
  try {
    if (record.receipt.key.client) {
      const requested = temporary((dir) => prepareClient(client, join(dir, "entry")));
      requireThat(requested === record.receipt.key.client, "A different caller was verified");
      engine.authorize(record);
      cpSync(record.path, staged, { recursive: true });
      return install({ image: record.receipt.image, client: requested });
    }
    return temporary((dir) => {
      const entry = join(dir, "entry");
      prepareClient(client, entry);
      engine.authorize(record);
      invoke("bash", ["framework/toolchain/verdict.sh", dir, record.path], installed());
      for (const dep of [...Object.keys(record.receipt.crates), "evolve"]) {
        requireThat(
          identity(tree(join(dir, "evidence", dep))) === identity(tree(join(record.path, "evidence", dep))),
          "The linked theorem differs from the selected program",
        );
      }
      for (const path of ["entry", "program", "evolve", "parts", "proofs.sha256", "evidence", "build-commands.txt"]) {
        cpSync(join(dir, path), join(staged, path), { recursive: true });
      }
      const receipt = {
        component: record.receipt,
        client: identity(tree(entry)),
        image: hashFile(join(staged, "program")),
        proofs: hashFile(join(staged, "proofs.sha256")),
      };
      save(join(staged, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
      return install({ image: receipt.image, component: record.receipt.image, client: receipt.client });
    });
  } finally {
    rmSync(staged, { recursive: true, force: true });
  }
}
