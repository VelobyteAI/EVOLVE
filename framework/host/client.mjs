import { cpSync, existsSync, mkdirSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { hashFile, identity, temporary, tree } from "./artifacts.mjs";
import { invoke, requireThat, save } from "./package.mjs";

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
    cpSync("framework/toolchain/Entry.antt", join(entry, "proofs/Lib.antt"));
  }
  return identity(tree(entry));
}

export function linkClient(engine, record, client, dest) {
  requireThat(!existsSync(dest), "Choose a fresh destination for the linked program");
  const staged = mkdtempSync(join(dirname(dest), ".evolve-client-"));
  try {
    if (record.receipt.key.plan.callerProof) {
      engine.authorize(record);
      cpSync(record.path, staged, { recursive: true });
      engine.authorize(record);
      renameSync(staged, dest);
      return {
        program: join(dest, "program"),
        image: record.receipt.image,
        client: record.receipt.key.client,
      };
    }
    return temporary((dir) => {
      const entry = join(dir, "entry");
      prepareClient(client, entry);
      engine.authorize(record);
      invoke("bash", ["framework/toolchain/verdict.sh", dir, record.path], process.cwd());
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
      engine.authorize(record);
      renameSync(staged, dest);
      return { program: join(dest, "program"), image: receipt.image, component: record.receipt.image };
    });
  } finally {
    rmSync(staged, { recursive: true, force: true });
  }
}
