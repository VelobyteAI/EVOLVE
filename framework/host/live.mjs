import { spawn } from "node:child_process";
import { identity } from "./artifacts.mjs";
import { requireThat } from "./package.mjs";
import { extendsSnapshot } from "./engine.mjs";

export function deployment(engine, root) {
    const caller = structuredClone(root);
    const prepared = new WeakMap();
    let active;
    let epoch = 0;
    function prepare(steps, where="", installation=engine) {
        requireThat(extendsSnapshot(engine,installation),"Caller installation changed");
        const record=installation.build({...caller,steps},where);
        const token=Object.freeze({id:identity(record.receipt),image:record.receipt.image});
        prepared.set(token,{record,installation});
        return token;
    }
    function activate(token, expected) {
        requireThat(prepared.has(token), "Selection belongs to another caller");
        requireThat(expected === epoch, "Serving generation changed");
        const {record,installation}=prepared.get(token);
        installation.authorize(record);
        active=token;
        return ++epoch;
    }
    function acquire(state) {
        requireThat(active, "No active implementation");
        const token=active;
        const {record,installation}=prepared.get(token);
        installation.authorize(record);
        const generation=epoch;
        let holders=0;
        function retain() {
            holders++;
            let open=true;
            function check() { requireThat(open,"Lease already released"); }
            return Object.freeze({
                state,generation,token,
                retain() {check(); return retain();},
                start() {
                    check();
                    const program=installation.authorize(record);
                    const completion=retain();
                    const child=spawn(program,[],{env:{},stdio:["pipe","pipe","pipe"]});
                    child.once("close",()=>completion.release());
                    return child;
                },
                release() { check(); open=false; holders--; },
                outstanding() { return holders; }
            });
        }
        return retain();
    }
    return Object.freeze({prepare,activate,acquire,generation:()=>epoch});
}
