import { readdirSync, realpathSync, statSync } from "node:fs";
import { join, sep } from "node:path";
import { hashFile, identity } from "./artifacts.mjs";
import { requireThat } from "./package.mjs";

export function sourceIdentity(root) {
  const base = realpathSync(root);
  const files = {};
  function add(path) {
    const actual = realpathSync(join(base, path));
    requireThat(actual.startsWith(base + sep) && statSync(actual).isFile(), "Invalid kit file " + path);
    files[path] = hashFile(actual);
  }
  function scan(path) {
    for (const file of readdirSync(join(base, path), { withFileTypes: true }).sort((a, b) =>
      a.name < b.name ? -1 : 1,
    )) {
      const item = join(path, file.name);
      if (file.isDirectory()) scan(item);
      else if (file.name.endsWith(".antt") || file.name.endsWith(".rt")) add(item);
    }
  }
  for (const directory of ["antt/lib", "antt/lib/native"]) {
    add(directory + "/antt-project.json");
    scan(directory + "/src");
  }
  for (const part of ["src", "proofs", "specs"]) scan("rattle/examples/zlib/cli/" + part);
  const source = identity(files);
  requireThat(source === "0d3d06d068a6abd916f9d5f3cda6876dd3f4d54803d6f1747ca12961ba89b323",
    "Unrecognized Rattle proof sources");
  return source;
}
