import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { requireThat } from "../host/package.mjs";
import { digest, identity } from "../host/artifacts.mjs";

export const oid = value => typeof value === "string" && /^[a-f0-9]{40}$/.test(value);

function git(repo, ...args) {
    return execFileSync("git", ["--no-replace-objects","-C",repo,...args], {maxBuffer:16*1024*1024});
}

function tree(repo, commit) {
    const data = git(repo, "ls-tree","-r","-z","--full-tree",commit);
    const decoded = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(data);
    const paths = new Map();
    for (const item of decoded.split("\0").slice(0,-1)) {
        const at = item.indexOf("\t");
        const [mode, type, hash] = item.slice(0,at).split(" ");
        const path = item.slice(at+1);
        requireThat(oid(hash) && !paths.has(path), "Invalid Git tree");
        paths.set(path,{mode, type, hash});
    }
    return paths;
}

export function route(repo, base, head) {
    requireThat(oid(base) && oid(head), "Expected exact base and candidate commits");
    const old = tree(repo,base);
    const next = tree(repo,head);
    const human = reason => ({lane:"human",base,head,reason});
    for (const [path, file] of old) {
        const after = next.get(path);
        if (!after || after.hash !== file.hash || after.mode !== file.mode) {
            return human("Existing files changed");
        }
    }
    const additions = [...next].filter(([path]) => !old.has(path));
    if (!additions.length) return human("No addition");
    const folders = new Set([...old.keys()].map(p => p.split("/").slice(0,2).join("/")));
    const pathRule = /^library\/[A-Z][A-Za-z0-9]{0,47}\/(?:operation\.antt|property\.antt|rule\.antt|proof\.antt|gain\.antt|body\.rt|proofs\.antt|invariants\.antt|requires\.antt)$/;
    for (const [path, file] of additions) {
        if (!pathRule.test(path) || file.mode !== "100644" || file.type !== "blob" ||
            folders.has(path.split("/").slice(0,2).join("/"))) return human("Outside the additive library");
    }
    requireThat(additions.length <= 256, "Too many files for one automatic submission");
    const parents = git(repo,"show","-s","--format=%P",head).toString().trim();
    requireThat(parents === base, "Submit one commit on the exact current base");
    const target = git(repo,"rev-parse",head+"^{tree}").toString().trim();
    return {lane:"library",base,head,target,changes:identity(additions), additions};
}

export function stage(repo, transition, dir) {
    requireThat(transition.lane === "library", "Automatic route denied");
    mkdirSync(dir, {mode:0o700});
    let size = 0;
    const manifest = [];
    for (const [path, file] of transition.additions) {
        const bytes = Number(git(repo,"cat-file","-s",file.hash).toString().trim());
        size += bytes;
        requireThat(bytes > 0 && bytes <= 524288 && size <= 2097152, "Outside source size allowance");
        const content = git(repo,"cat-file","blob",file.hash);
        requireThat(content.length === bytes, "Changed blob");
        const [,name,leaf] = path.split("/");
        const folder = join(dir,name);
        mkdirSync(folder, {recursive:true,mode:0o700});
        writeFileSync(join(folder,leaf),content,{flag:"wx",mode:0o600});
        manifest.push([path,digest(content)]);
    }
    return identity(manifest);
}
