import { copyFileSync, cpSync, existsSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { identity, tree } from "./artifacts.mjs";
import { requireThat, save } from "./package.mjs";

export function saveTheory(work, dest, state, input, entry) {
  requireThat(!existsSync(dest), "Choose a new destination");
  const stage = mkdtempSync(join(dirname(dest), ".evolve-theory-"));
  try {
    cpSync(join(work.root, "src"), join(stage, "src"), { recursive: true });
    copyFileSync(join(work.root, "antt-project.json"), join(stage, "antt-project.json"));
    const manifest = {
      state,
      input,
      entry: "Rattle.evolve.specs." + entry,
      source: identity(tree(join(stage, "src"))),
    };
    save(join(stage, "subject.json"), JSON.stringify(manifest, null, 2) + "\n");
    requireThat(!existsSync(dest), "Destination changed");
    renameSync(stage, dest);
    return { path: dest, ...manifest };
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
}
