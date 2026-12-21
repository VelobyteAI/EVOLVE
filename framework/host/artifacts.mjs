import { createHash } from "node:crypto";
import { chmodSync, copyFileSync, cpSync, existsSync, lstatSync, mkdirSync, mkdtempSync,
    readFileSync, readdirSync, renameSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { compile, link } from "./link.mjs";
import { requireThat, save, text } from "./package.mjs";

export const digest = bytes => createHash("sha256").update(bytes).digest("hex");
export const identity = object => digest(JSON.stringify(object));
export const hashFile = file => digest(readFileSync(file));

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
        rmSync(dest, {recursive:true, force:true});
    }
}

export function cache() {
    const dir = resolve(process.env.EVOLVE_HOME || ".evolve");
    mkdirSync(dir, {recursive:true, mode:0o700});
    const st = lstatSync(dir);
    requireThat(st.isDirectory() && st.uid === process.getuid() && !(st.mode & 0o077),
        "EVOLVE_HOME must be an owner-only directory");
    return dir;
}

export function checkRecord(record) {
    const {path, receipt} = record;
    const program = join(path, "program");
    requireThat(lstatSync(program).isFile() && hashFile(program) === receipt.image &&
        hashFile(join(path,"proofs.sha256")) === receipt.proofs &&
        identity(tree(join(path,"entry"))) === receipt.entry &&
        (!receipt.key.client || receipt.key.client===receipt.entry) &&
        identity(tree(join(path,"evolve"))) === receipt.source &&
        identity(tree(join(path,"evidence"))) === receipt.evidence, "Stored artifact has changed");
    requireThat(statSync(program).mode & 0o100, "Stored artifact is not executable");
    return program;
}

function load(path, key) {
    const receipt = JSON.parse(text(join(path, "receipt.json")));
    requireThat(identity(receipt.key) === key, "Wrong artifact receipt");
    const record = {path, receipt};
    checkRecord(record);
    return record;
}

export function artifact(key, work, dest, plan, output) {
    const dir = cache();
    const name = identity(key);
    const path = join(dir, name);
    if (!existsSync(path)) {
        link(work, dest, plan, output);
        compile(dest);
        const stage = mkdtempSync(join(dir, ".stage-"));
        try {
            cpSync(join(dest,"evolve"),join(stage,"evolve"), {recursive:true});
            cpSync(join(dest,"entry"),join(stage,"entry"), {recursive:true});
            cpSync(join(dest,"evidence"),join(stage,"evidence"), {recursive:true});
            for (const file of ["program","proofs.sha256","build-commands.txt"]) {
                copyFileSync(join(dest,file), join(stage,file));
            }
            chmodSync(join(stage,"program"),0o500);
            const receipt = {key, image:hashFile(join(stage,"program")), proofs:hashFile(join(stage,"proofs.sha256")),
                entry:identity(tree(join(stage,"entry"))),source:identity(tree(join(stage,"evolve"))),
                evidence:identity(tree(join(stage,"evidence")))};
            save(join(stage,"receipt.json"), JSON.stringify(receipt,null,2)+"\n");
            try {
                renameSync(stage,path);
            } catch (error) {
                if (!["ENOTEMPTY","EEXIST"].includes(error.code)) throw error;
            }
        } finally {
            rmSync(stage,{recursive:true,force:true});
        }
    }
    return load(path,name);
}
