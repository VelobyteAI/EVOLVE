import { readdirSync, lstatSync } from "node:fs";
import { join } from "node:path";
import { collect, requireThat, text } from "../host/package.mjs";

function visit(directory) {
    for (const name of readdirSync(directory)) {
        const path = join(directory, name);
        const stat = lstatSync(path);
        if (stat.isDirectory()) {
            visit(path);
            continue;
        }
        requireThat(stat.isFile(), "Invalid tree entry " + path);
        const s = text(path);
        requireThat(!/[\u0000-\u0008\u000b-\u001f\u007f\u202a-\u202e\u2066-\u2069\ufffd]/u.test(s),
            "Invalid text " + path);
        requireThat(!/[ \t]+$/m.test(s), "Trailing whitespace " + path);
        if (/\.(?:rt|mjs)$/.test(name)) requireThat(!/^\s*(?:\/\/|\/\*)/m.test(s), "Source comment " + path);
        if (name.endsWith(".antt")) requireThat(!/^\s*--/m.test(s), "Source comment " + path);
        if (/\.(?:sh|yml)$/.test(name)) requireThat(!/^\s*#(?!\!)/m.test(s), "Source comment " + path);
        if (directory === "framework/kernel") {
            requireThat(name.endsWith(".antt") && !/Rattle\.evolve\.specs\.(?:Op[A-Z]|Rule[A-Z]|Keys|Session|Catalog)/.test(s),
                "The mathematical kernel must be independent of the installed vocabulary");
        }
        if (directory === "framework/host") {
            requireThat(name.endsWith(".mjs") && !/from ["']\.\.\/ci\//.test(s),
                "Local use must be independent of publication");
        }
    }
}
for (const dir of ["framework","library","examples","tests",".github"]) visit(dir);
collect(["library"]);
