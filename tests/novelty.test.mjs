import assert from "node:assert/strict";
import { test } from "node:test";
import { cpSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { temporary } from "../framework/host/artifacts.mjs";
import { obligations } from "../framework/host/admit.mjs";
import { collect, workspace } from "../framework/host/package.mjs";

function prove(roots, names) {
  return temporary((dir) => obligations(workspace(dir, collect(["library", ...roots])), names));
}

test("a proved decomposition loses its novelty after another path reaches it", () => {
  temporary((root) => {
    const project = join(root, "base");
    mkdirSync(project);
    const add = (name) => cpSync("examples/letters/library/" + name, join(project, name), { recursive: true });
    add("Request");
    const sources = ["examples/letters/base", project, "tests/fixtures/shortcut"];
    prove(sources, ["Shortcut"]);
    add("Fallback");
    assert.throws(() => prove(sources, ["Shortcut"]), /GainShortcut.antt:.*(?:Mismatch|refl|Path)/);
  });
});

test("renaming a proof does not add a second capability", () => {
  temporary((root) => {
    const dir = join(root, "Again");
    mkdirSync(dir);
    for (const file of ["proof.antt", "rule.antt", "gain.antt"]) {
      const source = readFileSync("examples/contribution/library/Factor/" + file, "utf8");
      writeFileSync(join(dir, file), source.replaceAll("Factor", "Again"));
    }
    assert.throws(() => prove(["examples/contribution/library", root], ["Again"]), /GainAgain.antt:.*(?:Mismatch|refl|Path)/);
  });
});

test("a declaration cannot change its meaning by inspecting the installed registry", () => {
  const library = collect(["library"]);
  library.files.Swap.rule = "from Rattle.laws.specs.Meanings use height\n" +
    library.files.Swap.rule.replace("params = [ inferred ]", "params = [ inferred ]; rights = [ height ]");
  assert.throws(() => temporary((dir) => workspace(dir, library, true)), /Meanings/);
});
