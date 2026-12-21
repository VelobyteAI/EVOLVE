import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import { open } from "./engine.mjs";
import { verify } from "./admit.mjs";
import { text, requireThat } from "./package.mjs";

function main() {
    const {positionals, values} = parseArgs({allowPositionals:true, options:{
        library:{type:"string",multiple:true}, grants:{type:"string"}, index:{type:"string"},
        where:{type:"string"}, help:{type:"boolean"}
    }});
    const [command, file] = positionals;
    if (values.help || !command) {
        console.log("Usage: evolve check | list | verify PACKAGE_DIR | query|plan|build|run GRAPH.json [--library DIR] [--index STEPS.json] [--grants FILE] [--where FILE.antt]");
        return;
    }
    requireThat(["check","list","verify","query","plan","build","run"].includes(command), "Unknown command");
    requireThat(positionals.length === (["list","check"].includes(command) ? 1 : 2), "Wrong number of arguments");
    const proposal = command === "verify" && resolve(file);
    const input = !proposal && file && JSON.parse(text(file));
    const where = values.where && text(values.where);
    const index = values.index && JSON.parse(text(values.index));
    const extra = values.library?.map(p => resolve(p));
    const authority = values.grants && resolve(values.grants);
    process.chdir(fileURLToPath(new URL("../..",import.meta.url)));
    const print = data => console.log(JSON.stringify(data,null,2));
    if (proposal) return print(verify(proposal, extra));
    const engine = open({extra,index,authority});
    if (command === "check") return print({state:engine.state,index:engine.index.path});
    if (command === "list") return print(engine.catalog);
    if (command === "query" || command === "plan") return print(engine[command](input, where));
    const record = engine.build(input,where);
    if (command === "build") return print(record);
    const job = spawnSync(engine.authorize(record), [], {stdio:"inherit",env:{}});
    if (job.error) throw job.error;
    requireThat(job.status === 0, "Execution failed: " + (job.signal || job.status));
}
try {
    main();
} catch (error) {
    console.error(error.message);
    process.exitCode = 1;
}
