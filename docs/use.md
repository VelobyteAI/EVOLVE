# Using EVOLVE

Run these examples in Bash at the checkout root with [the kit](setup.md)
loaded. The CLI resolves file arguments against the calling directory. The
JavaScript modules expect the checkout as their working directory. No
package manager or online service is involved after installation.

```sh
out=$(mktemp -d)
export EVOLVE_HOME="$out/store"
base=(--library examples/letters/base --library examples/letters/library)
full=("${base[@]}" --library examples/letters/knowledge)
./evolve check "${full[@]}"
./evolve list "${full[@]}" | jq '.rules[] | select(.id=="Pack")'
```

`check` verifies the combined sources, builds or reuses the indexing program
and reports its identity. `list` exposes relations and rule shapes. The
package files supply the full definitions of laws, guards and proofs.
Repeated `--library DIR` options put project and shared packages in one
environment. This is local use. For the stricter contribution gate see
[Contributing](../CONTRIBUTING.md).

## Describe the program

```json
{
  "nodes": [["Envelope", [], [1,0]]],
  "output": 1,
  "steps": [{"rule":"Expose","at":[1]}, {"rule":"Tune","at":[2]}],
  "ask": {"within":[1]},
  "goals": [["Marked", [], [2]], ["Present", [], [2]]],
  "rounds": 16,
  "depth": 4
}
```

A row is `[name, parameters, wires]`. A computation's first wire is its
output. The remaining wires are its ordered arguments. Wire zero carries
the input byte vector. Each other wire must have one producer. The primary
output defaults to wire one. Logical goals can also have no wires.

| Field | Meaning |
| --- | --- |
| `nodes` | Original computation obligations. Abstract relations may need realization. |
| `output`, `observe` | Primary result and additional exported wires in caller order. The latter may repeat. |
| `requires` | Pairs `[relation,args]` on input zero. These are part of the original contract. |
| `interface` | `process` by default. Use `component` when the Rattle caller will prove the input conditions. |
| `steps` | Ordered requests for changes. Omit them to start at the root. |
| `ask` | Filter only the next opportunities shown by `query`. An empty request matches any rule. |
| `goals` | Ask for the status and possible sufficient premises of each relation. |
| `hints` | Additional candidates for open or inferred parameters. |
| `parameters` | Optional exact vector for each requested step, including empty vectors. |
| `rounds`, `depth` | Maximum closure sweeps and additional default realization steps. Defaults are 16 sweeps and (root size + 1) times (rule count + 1) steps. The response includes both bounds. |
| `restrictSteps` | Length of the step prefix seen by the local joint restriction. A pin uses this to keep automatic completions outside the original restriction. |

Numbers are nonnegative integers. Use decimal strings for values above
`9007199254740991`. Parameter positions can contain `{"key":"Concatenate"}`
to name an installed relation. A native argument must fit in a `u64`.

A request can name a `rule`. `at` matches the entire ordered list of
producer outputs, and `within` bounds the set of outputs. `lock` fixes
zero-based parameter indices. `bind` fixes local pattern wires to actual
wires. Both are objects with decimal index keys. Omitted fields and empty
site lists leave that dimension unconstrained.

## Find the missing proof

Use `patterns` to see the next structural matches without expanding their
parameter products. Each path corresponds to a prefix of actual choices.
The patterns carry the bound parameters, open slots, local-to-actual wire
bindings, original domains and residual templates. A singleton list in a
template parameter denotes a variable. Local wire numbers refer to the
`links` table. A pattern still needs its guard, premises and surrounding
context checked. `query` does this for the requested points. Its
`implications` and each goal's `sufficient` also expose symbolic matches,
including when a sample for an open slot is missing.

`possible` runs the same query with all declared grants hypothetically
available. The result is marked as hypothetical. It issues no executable.
`diagnose` asks for a complete default or reports the unresolved frontier,
including an explicit depth limit. `exhausted` refers to the current
grants, supplied candidate values and evidence rounds. Exhaustion of that
finite search says nothing about other domains, limits or future proofs.

```sh
for variant in before after
do
  args=("${base[@]}")
  if test "$variant" = after
  then
    args=("${full[@]}")
  fi
  ./evolve query examples/letters/at-site.json "${args[@]}" |
    jq '.alternatives[0].options[] | select(.rule=="Pack") | {at,params,selectable,missing}'
done
```

The first environment exposes `Pack` with the missing `Marked` premise on
wire 2. The added theorem `Recognize` establishes `Marked` and `Present`
together from `Block`. The second environment can select `Pack`.

Read `valid`, `topology` and `rejectedInputs` first. Each `alternative` is
a plan after the requested steps. Its `known` facts and `evidence` refer to
that plan. `options` describes next steps. An option reports its guard,
required and missing facts, grant check, topology, and the contextual
conditions under `preserves`. A false `retained` means a wire the rule
would hide is still referenced. A false `observable` means the caller
exports it. `blocked` reports failed request prefixes and local restriction
failures. Absence within a bound does not prove no solution exists.

`selectable` concerns one rewrite. `linkable` requires a complete graph
and satisfaction of the final schedule policy. `runnable` additionally
requires the standalone interface. `pending`, `unmet`, `invalidInputs`,
`rights` and `inputEvidence` help explain completion. The full closure
reports all uses. Each selection and call instead traces its own premises
back through prior uses and replays that subset under the current grants.
A joint step occurs once even when several conclusions are needed.
This need not be the shortest possible proof. `finite` and
`saturated` have the specific meanings in [the contract](../SPEC.md).

## Choose, branch and replay

Use `explore` for immutable branches. This example narrows two choices
together, undoes only the last change, and compares the remaining answers.

```js
import { open } from "./framework/host/engine.mjs"
import { explore } from "./framework/host/explore.mjs"
const engine = open({extra: ["base","library","knowledge"].map(s => "examples/letters/" + s)})
const root = explore(engine, {nodes: [["Envelope", [], [1,0]]]})
const exposed = root.select({rule:"Expose"})
const x = ["arg",1,0], y = ["arg",2,0]
const choices = exposed.select({rule:"Tune"}, {rule:"Pack"}).restrict(["<=", ["*",x,y], 32])
const limited = choices.restrict(["<=",16,x], ["<=",2,y])
const delta = limited.changes()
const earlier = limited.undo().query()
const selected = limited.pin()
```

In JSON, supply `constraints` as a list of formulas. Each `arg` indexes a
step and parameter, both from zero. Use naturals, `+`, `-` (truncated),
`*`, `/` or `%` (AnTT natural arithmetic), `=`, `<=`, `<`, `and`, `or`
and `not`. Missing positions fail even inside negation. Use the same
position in several constraints to relate choices. For arbitrary total
predicates use `--where`. Neither form supplies a program fact.

```sh
choices=("${full[@]}" --where examples/letters/Limit.antt)
./evolve query examples/letters/combined.json "${choices[@]}" |
  jq '[.alternatives[] | [.steps[].params[]]]'
jq '.parameters = [[], [16], [2]]' examples/letters/combined.json > "$out/point.json"
./evolve pin "$out/point.json" "${choices[@]}" > "$out/pin.json"
./evolve plan "$out/pin.json" "${choices[@]}" | jq .schedule
printf Hello | ./evolve run "$out/pin.json" "${choices[@]}"
```

The six pairs are `(8,1) (8,2) (8,4) (16,1) (16,2) (32,1)`.
The pinned program writes `ABHello`. Change a copy of the JSON to branch.
Reopen an earlier input to undo. A pin fixes the selected rules, locations,
parameters and local bindings and sets default depth to zero. Keep the
same library and caller files for exact reproduction. A pin alone records
neither the source versions nor an authorization.

`--where FILE` defines `allowed` on a list of parameter vectors. It filters
the searcher's branch. `--boundary FILE` defines a caller schedule law,
a decision and their equivalence. See [Linear.antt](../examples/letters/Linear.antt).
The latter can block execution even when intermediate steps are selectable.
`--grants FILE` reads a JSON array of operator-issued capability numbers.
The default is empty. The grants in the examples are test data.

```sh
./evolve query examples/letters/shared.json "${full[@]}" --boundary examples/letters/Linear.antt
./evolve plan examples/letters/default.json "${full[@]}" --grants examples/letters/grants.json
./evolve query examples/families/open.json --library examples/families/library
./evolve plan examples/families/exact.json --library examples/families/library
```

## Reason outside a program

```sh
./evolve derive examples/knowledge/hypotheses.json --library examples/knowledge/library --to "$out/proof"
./evolve derive examples/property/question.json --library examples/property/library
./evolve space examples/letters/combined.json "${choices[@]}" --to "$out/space"
cp examples/letters/Client.antt "$out/space/src/Client.antt"
printf 'pub mod Client\n' >> "$out/space/src/Lib.antt"
(cd "$out/space" && "$ANTT" check --no-cache src)
```

`derive` accepts `given`, `goals`, `hints` and `rounds`. Its exported
`Question.derive` is conditional on the supplied hypotheses. Graph execution
does not accept `given`. `space` exports a checked AnTT project with
`Rattle.evolve.specs.Space.allowed`, `linkable`, `executable`, `inspect`,
`resolve` and `exact`. Supply a whole vector to probe a point without
materializing the other parameter combinations. The project contains local
mounts to the current kit. Recreate it after moving the kit.

For instance [Capacity](../examples/bounds/library/Capacity/proof.antt)
is a proof for arbitrary positive moduli. The following asks about wire
17, even though no facts have been supplied about it.

```sh
./evolve verify examples/bounds/library
./evolve verify examples/bounds/exclusions --library examples/bounds/library
./evolve derive examples/bounds/question.json --library examples/bounds/library \
  --library examples/bounds/exclusions | jq '[.goals[] | [.established,.refuted]]'
```

The first answer follows from the rule for any length on that wire.
The second remains unproved. The third is refuted by `ZeroCapacity`.
`proof` and `counterproof` show the corresponding dependencies. Passing a goal supplies candidate wire and
parameter values only. Only actual hypotheses and checked consequences
participate in the premise match.

## Use a Rattle component

```sh
./evolve link examples/concatenate.json --client examples/client --to "$out/twice"
printf Z | "$out/twice/program"
./evolve link examples/export/program.json --library examples/letters/base --client examples/export --to "$out/exports"
printf HELLO | "$out/exports/program"
printf HELLO | ./evolve run examples/caller/program.json "${base[@]}" --client examples/caller
```

The first client calls `evolve::process` twice and writes nine copies of `Z`.
The second calls `evolve::observe` and writes `BHELLOABHELLOBHELLO`.
The third constructs a conforming input before `evolve::assemble` and
writes `ABHELLO`. Rattle checks the caller's proofs too. A client directory
contains `src/main.rt` and optional `specs` and `proofs`. If proofs are absent,
the standard CLI proof template is tried. Custom I/O needs matching proofs.

The normal `run` command reads raw stdin and writes raw stdout. Status 2
denotes a rejected input in the process interface. A custom main owns its
exit contract. `build` prints the artifact directory and receipt. A binary
copied outside the launcher has no automatic grant checks.

### State and histories

A Rattle client can call `evolve::drive(initial, &events)` on a process
component. Both the state and each event are byte vectors. The caller owns
the encoding. Each input is the event followed by the current state. Use
fixed-size events or a self-delimiting encoding when that matters. The
primary result is the next state. The returned history has one row per
committed step, starting with the new state and followed by the requested
exports in order. The driver checks each input before invoking the
computation. A rejected event returns status 2, leaves the state as of the
last accepted transition and produces no row. No later event is consumed.
Success returns status 0.

The [journal caller](../examples/history/src/main.rt) proves the state and
status for every starting value. It exercises two accepted events and one
rejection. Run it using the same proved linking interface.

```sh
./evolve link examples/history/program.json "${base[@]}" --client examples/history --to "$out/journal"
printf abc | "$out/journal/program" | od -An -tu1
```

[History.lift](../framework/kernel/History.antt) transports the selected
trace to the original caller graph. `progress` relates its length to the
request list and success. `invariant` lifts an arbitrary one-step state
invariant through successes and rejections. An event can describe an
external effect. Performing that effect and establishing that the real
effect corresponds to its description belong to the calling application.
The adapter uses recursion and stores its trace. Use finite batches within
the process stack and memory budget.

## Pin an installation and operate it

```sh
./evolve pack "$out/pin.json" "${choices[@]}" --to "$out/saved" > "$out/receipt.json"
digest=$(jq -r .digest "$out/receipt.json")
./evolve restore "$out/saved" --digest "$digest"
```

Preserve the digest through a trusted channel. A pack includes code, all
library roots flattened by package name, the framework, caller inputs,
proofs, selected and index artifacts, and Git provenance where available.
Keep the toolchain separately. Restore uses the corresponding reviewed
framework and archived packages. Supply present grants explicitly. It
checks the reproduced choice, schedule, client and image. A fresh private
`EVOLVE_HOME` forces rebuilding.

The synchronous host API supports another program driving search.

```js
import { open, pin } from "./framework/host/engine.mjs"
import { deployment } from "./framework/host/live.mjs"

const lib = open({extra: ["examples/contribution/library"]})
const root = {nodes: [["Postings", [], [1, 0]]]}
const first = lib.query(root).alternatives[0]
const use = first.options.find(o => o.rule === "Factor" && o.selectable)
const request = {...root, steps: [{rule: use.rule, at: use.at}]}
const saved = pin(request, lib.plan(request))
const artifact = lib.build(saved)
const executable = lib.authorize(artifact)
const live = deployment(lib, root)
const token = live.prepare(saved.steps)
live.activate(token, 0)
const lease = live.acquire({request: 1})
const child = lease.start()
lease.release()
child.stdout.pipe(process.stdout)
child.stdin.end(Buffer.from([2, 2, 3, 0]))
```

The optional host `where` argument is AnTT source text. `open` accepts
`authority` and `boundary` as paths. A deployment can prepare a program
from an additive installation using `prepare(steps, where, nextLibrary)`.
Activation checks the expected generation. Keep a prior token to roll back
under current authority. Retain a lease before deferring work and release
each holder once. Running children retain their own holder until close.
The application owns state synchronization, external resources and any
migration. Activation is local to this process and independent of publication.

An installed token pins the compiled code and checked evidence. Changing
sources in place invalidates a search session but never silently changes
a mounted token. Keep its private store intact. A deferred invocation checks
the caller boundary and current grant file again. Launch hashes the opened
file and passes that descriptor to the child through Linux procfs. Revocation
does not cancel a process already started. Once all leases and children
are finished, `live.retire(token)` prevents further activation of an
inactive token. It never deletes the evidence.

`live.diagnostics()` reports holder and invocation counts. Pass an optional
third argument `{observe(event) { ... }}` to receive local preparation,
activation, start, finish and retirement events, including the exact
generation, token and image. A finish includes elapsed nanoseconds and
exit status. No request payload or caller state is sent to the observer.
Callbacks run asynchronously and callback failures are counted separately.
