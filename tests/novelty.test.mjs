import assert from "node:assert/strict";
import { test } from "node:test";
import { cpSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { temporary } from "../framework/host/artifacts.mjs";
import { obligations } from "../framework/host/admit.mjs";
import { collect, invoke, workspace } from "../framework/host/package.mjs";

function prove(roots, names) {
  return temporary((dir) => obligations(workspace(dir, collect(["library", ...roots])), names));
}

test("a gratuitous extra setting of a property is provably unable to distinguish its subject", () => {
  temporary((dir) => {
    const work = workspace(dir, collect(["library", "tests/fixtures/reindex"]));
    work.module("NoAlias", `from Rattle.evolve.specs.Catalog use world, library
from Rattle.evolve.specs.Keys use Shifted, Commutative
from Rattle.laws.specs.Gain use Distinguishes, noReindexing, Subjects
from Prim.Native.Nat use ℕ
from std.List use [], ◌∷◌
from Rattle.laws.specs.Network use symbol
from Rattle.laws.specs.Release use extract
from Rattle.laws.specs.Model use Operation
from native.List use drop
from std.Path use refl

abbrev original : Operation
original = extract (symbol library Commutative) refl

abbrev alias : Operation
alias = extract (symbol library Shifted) refl

pub duplicate : ¬ Distinguishes world alias original
duplicate = noReindexing world alias original λ p ok.
    (drop 1 p, ok, λ _. refl, λ xs sample. (λ h. h, λ h. h))

pub reorder : (x y : ℕ) → Subjects [ x, y ] [ y, x, y ]
reorder x y k = grind_qf`);
    invoke(process.env.ANTT, ["check", "--no-cache", "-j", "4", "src"], work.root);
  });
});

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
  library.files.Swap.rule = "from Rattle.laws.specs.Meanings use definitions\nfrom native.List use length\n" +
    library.files.Swap.rule.replace("params = [ inferred ]", "params = [ inferred ]; rights = [ length definitions.keys ]");
  assert.throws(() => temporary((dir) => workspace(dir, library, true)), /Meanings/);
});

test("the proposed call must inhabit its declared input conditions", () => {
  temporary((folder) => {
    const source = "examples/tickets/library";
    cpSync(source, folder, { recursive: true });
    const file = join(folder, "Remaining/gain.antt");
    const data = readFileSync(file, "utf8");
    writeFileSync(file, data.replace("[ [ 9, 7 ] ]", "[ [] ]"));
    assert.throws(() => prove([folder], ["Remaining"]), /GainRemaining.antt:.*(?:Refused|Mismatch|omega)/);
  });
});

test("a guard cannot create a gain on a sample outside its own domain", () => {
  const library = collect(["library", "examples/tickets/library", "examples/tickets/wider"]);
  const body = library.files.AvailableHead;
  body.requires = library.files.HeadTicket.requires;
  body.gain = body.gain.replace("BodyGain, distinct", "BodyGain, Callable, distinct") + `
pub callable : Callable world library AvailableHead
callable = (_, refl, refl, [], refl, [ [ 9, 7 ] ], refl, refl, refl, refl, (omega, tt))
`;
  assert.throws(() => temporary((dir) => obligations(workspace(dir, library), ["AvailableHead"])),
    /GainAvailableHead.antt:.*(?:Mismatch|refl|Path|Pair|Expected)/);
});
