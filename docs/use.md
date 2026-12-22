# Using EVOLVE

Run these examples in Bash at the checkout root with [the kit](setup.md)
loaded. CLI and JavaScript file arguments are relative to your calling
directory. From a different project use absolute paths to the launcher and
package roots. Import [framework/api.mjs](../framework/api.mjs) by file path or
file URL. No package manager or online service is involved after installation.
Use fresh destinations for the examples that write files.

```sh
out=$(mktemp -d)
export EVOLVE_HOME="$out/store"
base=(--library examples/letters/base --library examples/letters/library)
full=("${base[@]}" --library examples/letters/knowledge)
./evolve check "${full[@]}"
./evolve list "${full[@]}" | jq '.rules[] | select(.id=="Pack")'
./evolve show Pack "${full[@]}" | jq -r '.source.rule'
```

`check` verifies the combined sources, builds or reuses the indexing program
and reports its identity. `list` exposes relations and rule shapes. Use
`show NAME` to inspect the package digest and actual laws, guards and proofs.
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
| `match` | Request joint rows with shared variables and optional bindings. |
| `settings`, `fixed` | Declare caller parameter domains and lock individual positions. |
| `constraints` | Joint restrictions on caller settings and the requested changes. |
| `order` | Exact execution order as a list of producer output wires. |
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

Start with a question about the graph as supplied. `outline` follows a
sequence of structural changes and exposes the next structural branches.
It carries symbolic slots and equations across multiple requests before you
choose their parameters. A displayed path may still fail a guard, proof,
connection, policy or permission check.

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
including an explicit depth limit. `exhausted` reports whether the finite
scope has been closed. An open setting, an unbound open parameter, a
truncated frontier or an unfinished proof closure can preclude this.
Inspect `completeDepth`, `completeProofs` and individual `cases` on a miss.
`settings-conflict` indicates an empty caller domain after locking.

`deepen` repeats the diagnosis with larger proof and construction bounds
when either frontier is incomplete. It returns the attempts and final
question and includes a pin on success. The JS generator yields each
`{request,result,pinned?}`. Use `--levels` or stop the generator to bound
the number of attempts. Cyclic constructions or infinite theories can
continue indefinitely. Deepening does not invent open parameter values.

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

```sh
./evolve outline examples/letters/combined.json "${full[@]}" | jq '.paths[0].steps'
./evolve query examples/letters/at-site.json "${full[@]}" --to "$out/site" |
  jq '.theory | {entry,source}'
jq '.rounds = 0' examples/letters/combined.json > "$out/shallow.json"
./evolve deepen "$out/shallow.json" "${full[@]}" --levels 6 | jq '.attempts'
```

The first environment in the loop exposes `Pack` with the missing `Marked` premise on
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
import { open, explore } from "./framework/api.mjs"
const engine = open({extra: ["base","library","knowledge"].map(s => "examples/letters/" + s)})
const root = explore(engine, {nodes: [["Envelope", [], [1,0]]]})
const exposed = root.select({rule:"Expose"})
const x = ["arg",1,0], y = ["arg",2,0]
const choices = exposed.select({rule:"Tune"}, {rule:"Pack"}).restrict(["<=", ["*",x,y], 32])
const limited = choices.restrict(["<=",16,x], ["<=",2,y])
const delta = limited.changes()
const earlier = limited.undo().query()
const selected = limited.pin()
console.log(earlier.alternatives.length, selected.steps.map(s => s.lock))
```

In JSON, supply `constraints` as a list of formulas. `["arg",i,j]` indexes a
step and parameter and `["setting",k]` indexes a caller setting, all from zero. Use naturals, `+`, `-` (truncated),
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
parameters, caller settings, local bindings and execution order. It sets
additional default depth to zero. Keep the
same library and caller files for exact reproduction. A pin alone records
neither the source versions nor an authorization.

`--where FILE` defines `allowed` on a list of parameter vectors. With
caller settings the first vector contains those values. The remaining
vectors are the requested step prefix. With no settings it receives only
the step prefix. It filters the searcher's branch. `--boundary FILE` defines a caller schedule law,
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

## Choose caller settings and call order

A caller setting can be a relation key or a natural. Use `["setting",i]`
in a node's name or arguments, in requirement arguments, in a goal, or in
a constraint. `{"choices":[8,16,32]}` is closed. `{"default":8}` offers a
point in an open domain. Hints can supply other candidates. Use
`"fixed":{"0":16}` or `explore(...).set(0,16)` to choose before enumeration.
A point outside the declared choices cannot be selected.

```sh
family=(--library examples/families/library)
./evolve configurations examples/families/problem.json "${family[@]}" |
  jq '{closed, viable:[.points[] | select(.choice) | .values]}'
./evolve orders examples/order/program.json --library examples/letters/base \
  --boundary examples/order/RightFirst.antt | jq '.paths[0].alternatives'
```

`configurations` gives the full question and the selected completion
or `null` per candidate. Six of nine points work here. `query` and `plan`
focus on the first viable point. If none works, `query` describes the
first candidate and `diagnose` gives all failures. `orders` lists the
dependency-respecting schedules with their permission and input evidence.
Only `[3,2,1]` passes the example schedule policy.

Add `--index STEPS.json` to replace the match filter. Add
`--resolver GRAPH.json` to select the first successful caller point with a
checked Rattle worker. In `open` pass the parsed `index` or `resolver` data.
See the [examples](../README.md#change-evolve-through-the-library).
A worker needs its own current rights. Reopen a session after a source,
authority or policy change. `difference(oldPage,newPage)` compares two
answers, including answers from separate installations.

## Reason outside a program

```sh
./evolve derive examples/knowledge/hypotheses.json --library examples/knowledge/library --to "$out/proof"
./evolve derive examples/property/question.json --library examples/property/library
./evolve derive examples/knowledge/joint.json --library examples/knowledge/library | jq '.matches'
jq 'del(.given)' examples/tickets/witness.json > "$out/need.json"
./evolve derive "$out/need.json" --library examples/tickets/library \
  --library examples/tickets/split | jq '{matches,providers}'
./evolve derive examples/tickets/witness.json --library examples/tickets/library \
  --library examples/tickets/split --to "$out/ticket" | jq '.matches'
./evolve space examples/letters/combined.json "${choices[@]}" --to "$out/space"
cp examples/letters/Client.antt "$out/space/src/Client.antt"
printf 'pub mod Client\n' >> "$out/space/src/Lib.antt"
(cd "$out/space" && "$ANTT" check --no-cache src)
```

`derive` accepts `given`, `goals`, `match`, `hints` and `rounds`. Its exported
`Question.derive` is conditional on the supplied hypotheses. Graph execution
does not accept `given`.

Both `derive` and `query` accept `match.rows`. A singleton list such as
`[0]` in a head or argument position denotes a variable. Wire numbers are
local variables in a separate namespace. Repetition enforces agreement
across all rows. Use `match.lock` and `match.bind` for constants.
The [joint example](../examples/knowledge/joint.json) finds all
rows with two ports whose result has the property `Flags`. The ticket
example sets `match.existential` to include private witnesses. Consume
them together with `Question.simultaneous` or project the desired rows
using `Question.obtain`. The private numbers have no executable use.
`Question.exact` relates each assignment to the matches on the searched facts.

With `given` removed, the same example finds no matches. Its `providers`
show `Split` with the missing `Stocked` premise on wire 7. This backward
lookup matches the requested rows jointly against the conclusions of
each single rule. It uses the declared candidates, hints, requested constants
and available wire names. The result includes guard, grant and domain
checks. A provider's private numbers belong to that proposal only. They
supply no evidence. To follow a longer chain, ask about a missing row as
a goal. For open domains supply hints or locks and inspect the symbolic
templates too.

`derive --to` and `query --to` include `Answer.agrees` for the raw result
and `subject.json` for its input and identity. `verify --to` exports
admission obligations. `space` exports a checked AnTT project with
`Rattle.evolve.specs.Space.allowed`, `linkable`, `executable`, `inspect`,
`resolve` and `exact`. Supply a whole vector to probe a point without
materializing the other parameter combinations. For a variable caller use
`allowedAt`, `linkableAt` and `resolveAt` with both the settings vector and
the step vectors. The [point tests](../tests/project.test.mjs) decide two
assignments in a space of 2⁶⁰ possibilities. The project contains local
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

Write `["!",[{"key":"Slot"},31,0],[17]]` to ask for or assume a denial
of the third goal. Logical denial requires a proof of contradiction at
the same assignment. An unanswered goal carries no such proof. Neither
denials nor hypothetical facts can be used as producers.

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

Use `evolve::audit` to obtain the result, ordered exports and checked
boundary log. Each call records the package key, native arguments and
wire labels. The final marker identifies the exports. See the
[execution tests](../tests/execution.test.mjs) for the exact format.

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
./evolve restore "$out/saved" --digest "$digest" | jq '.receipt.image'
printf Hello | ./evolve resume "$out/saved" --digest "$digest"
```

Preserve the digest through a trusted channel. A pack includes code, all
library roots flattened by package name, the framework, caller inputs,
proofs, selected, index and optional resolver artifacts, and per-root Git
provenance where available.
Keep the toolchain separately. Restore uses the corresponding reviewed
framework and archived packages. Supply present grants explicitly with
`--grants FILE`. Stored grants are historical evidence only. Restore checks
the reproduced choice, schedule, client and image. Resume performs that
check and invokes the result. A fresh private `EVOLVE_HOME` outside the pack
forces rebuilding. `recover(path,digest,authority)` returns the reopened
engine, record and a checked `run` function. Once the digest and included
launcher have been independently verified, the copy in the pack can run
with the installed kit offline.

The synchronous host API supports another program driving search.

```js
import { open, pin, deployment } from "./framework/api.mjs"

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

## Keep sharing explicit

Local use, including deployment, installs no transport. To share an addition,
supply a transport and approve its exact source and destination. This example
uses an in-memory callback.

```js
import { open, verify, contribution, sharing } from "./framework/api.mjs"
const base = open()
const verified = verify("examples/knowledge/library")
const { subject } = contribution(verified)
const local = sharing(base, {
  forward(destination, payload) {
    return [destination, Object.keys(payload.packages)]
  }
})
const once = local.allowForward("local-review", verified, subject)
console.log(local.forward(once, "local-review"))
```

Reporting is independent. `deployment(...,{collect:true})` permits local
aggregation. Only an explicit `allowReport(destination,operator)` followed
by `report(grant,destination)` sends the active implementation digest and
mean elapsed nanoseconds for its successful processes to the configured
callback. It includes no inputs, raw samples or failed trials. A change to
the approved payload requires fresh permission. Either grant can be revoked
with `revoke(grant)` and is consumed on delivery. The application chooses
and trusts its callbacks. No consent is stored in an archive.

In a Git checkout, `./evolve history` reads admission and benchmark receipts
from first-parent commits. It groups comparisons by objective, setting, input,
output and baseline image. Malformed records appear in `skipped`. These are
unauthenticated repository records. Check publisher provenance separately.
Private deployment measurements never populate this history automatically.
