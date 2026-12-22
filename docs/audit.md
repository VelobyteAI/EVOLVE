# Evidence map

A receipt identifies one installation. Pair it with the exact Git commit,
tree, tool digests, invocation and current authority. The commands here are
local. Keep the resulting files in a private directory. The [review guide](../HANDOFF.md)
identifies the separate questions about the specification, proofs and actual use.

## Reproduce a qualification

After [setup](setup.md), start at a clean checkout root. The optional
`ANTT_CORE` check uses both upstream kernels. `EVOLVE_TRIAL_DIR` must name
a new directory. The full suite needs working Linux bubblewrap namespaces.

```sh
set -eo pipefail
evidence=$(mktemp -d)
git rev-parse HEAD 'HEAD^{tree}' | tee "$evidence/revision"
git status --porcelain
export EVOLVE_HOME="$evidence/store"
export EVOLVE_CORE_LOG="$evidence/foundation.log"
export EVOLVE_TRIAL_DIR="$evidence/trial"
bash tests/qualify.sh 2>&1 | tee "$evidence/qualification.log"
ls "$evidence/trial"
```

The local suite runs many independent scenarios.
The ten-minute deadline applies to one hosted admission from trigger creation.

[foundation.sh](../tests/foundation.sh) builds a fresh standalone project and
checks every declaration. With `ANTT_CORE` it rechecks the elaborated items
using `--kernel both --allow-native-ext nat`. The log includes the hashes
and dependency reports of the named conclusions. A generated installation
adds its actual selection, schedule and preservation terms. Checking those
specifications alone does not recompile native bodies. The Node tests and
Git rehearsal also run the Rattle proof and verdict steps.
With `EVOLVE_TRIAL_DIR` the suite rechecks the final worker and program
specifications. With `ANTT_CORE` it retains `worker.log` and `program.log`
beside their records. Pass an installation to `bash tests/foundation.sh DIR`
to repeat the check separately.

For the optional runner provisioning check set `EVOLVE_CHECK_PREPARED=1`.
It exercises the fixed runner path with read-only mounted tools, a denied
digest and the expected digest. This requires the pinned bubblewrap build.

## Where to challenge a claim

| Claim | Checked statement or enforcement | Exercise |
| --- | --- | --- |
| A definition survives additions on its earlier subjects | [Hierarchy.extends](../framework/kernel/Hierarchy.antt), generated `Admission.preserves` and `Checked.checked` | [Grow a class vocabulary](../tests/theory.test.mjs) and compare earlier positive and negative results |
| A tuple of bindings is an actual match | [Relation.answers](../framework/kernel/Relation.antt) in both directions, [Inquiry.advertised](../framework/kernel/Inquiry.antt), `Match.sameOffers` and `Match.sameInstances` | [Shared parameters and wires](../tests/theory.test.mjs), [worker replacement](../tests/rehearse.mjs) |
| Inferred facts are well formed and share witnesses | [Closure.project, witnessesFor and wellFormed](../framework/kernel/Closure.antt), `Question.simultaneous` and `Question.obtain` | [A separate proof consumer](../tests/tickets.test.mjs), [an invalid parameter](../tests/correspondence.test.mjs) |
| A completed closure supplies its scoped consequences | [Saturation.fixed, established and provided](../framework/kernel/Saturation.antt), [Enumeration.recovered](../framework/kernel/Enumeration.antt) | [Recover facts after fusion](../tests/hidden.test.mjs) and [exhaust proof rounds](../tests/search.test.mjs) |
| A change preserves the caller and context | [Cut.cut](../framework/kernel/Cut.antt), `Select.successor`, `Release.observe` | [Repeated uses and shared consumers](../tests/library.test.mjs), [directional alternatives](../tests/buckets.test.mjs) |
| Search covers the stated domain | `Enumeration.advertised`, `Assignments.respects`, [Project.exhaustive](../framework/kernel/Project.antt), `Orders.enumerated` and `Orders.delivered` | [Open and finite settings](../tests/project.test.mjs), [six joint choices](../tests/search.test.mjs), [a required noncanonical order](../tests/orders.test.mjs) |
| A supported construction yields a complete plan | [Contract.deliversDefault](../framework/kernel/Contract.antt), [Default.eventual](../framework/kernel/Default.antt), `Coverage.supported` and `Limits.noLongerRoute` | [Cycle and depth](../tests/defaults.test.mjs), [resolver agreement](../tests/resolver.test.mjs) |
| Generalization preserves earlier points | [Family.chain and additional](../framework/kernel/Family.antt), `Continuity.contextual`, `Run.previousCaller` and `Run.previousExports` on upgrades | [Overlap and partial guards](../tests/families.test.mjs), [strict extension](../tests/extension.test.mjs) |
| An addition supplies new value | [Gain](../framework/kernel/Gain.antt), [Separation](../framework/kernel/Separation.antt), `Admission` witnesses for this base | [Countermodels, aliases, vacuous inputs](../tests/novelty.test.mjs), [a genuinely wider body](../tests/tickets.test.mjs) |
| Selection equals the record and checked call trace | `Answer.agrees`, `Run.exactSchedule`, `Run.legalOrder`, `Run.certify`, [Execution.Recorded](../framework/kernel/Execution.antt) and `evolve::audit` | [Alter the receipt](../tests/correspondence.test.mjs) or [change the body, argument or exported producer](../tests/execution.test.mjs) |
| The original observation holds through a history | [History.lift, progress and invariant](../framework/kernel/History.antt), `Run.original` and the client's [ledger](../examples/tickets/specs/Ledger.antt) | [Conservation and exhaustion](../tests/tickets.test.mjs), [typed encodings](../framework/kernel/Encoding.antt) |
| An installed replacement leaves earlier work intact | [Deployment](../framework/host/live.mjs), image and grant checks at use | [Activate, defer, roll back and revoke](../tests/runtime.test.mjs) |
| The contributions can be recovered and shared selectively | [Bundle verification](../framework/host/bundle.mjs), [consent](../framework/host/sharing.mjs) | [Offline restoration](../tests/recovery.test.mjs), [separate permissions](../tests/sharing.test.mjs) |
| Performance claims have a fixed scope | [Objective.Equivalent and improves](../framework/kernel/Objective.antt), [paired measurements](../framework/host/measure.mjs) | [Negative controls](../tests/measured.test.mjs), [record grouping](../tests/history.test.mjs) |
| Publication concerns the exact verified transition | [Tree classification](../framework/ci/transition.mjs), [sandbox](../framework/ci/sandbox.mjs), [publisher](../framework/ci/publication.mjs) | [Changed subjects and attempts](../tests/control.test.mjs), [local squash and reopening](../tests/rehearse.mjs) |

## Inspect the operating evidence

The rehearsal saves `simulation.bundle`, the per-addition reports, `queries.json`,
`workers.json`, `simulation.json` and the final `worker` and `program` records.
The bundle contains artificial local commits. Each addition has a verified
base and head, two checks using the preinstalled toolchain, a simulated API
decision and a real local Git tree after the squash. The test reopens each
one with an empty store and compares the installation and worker identities
to the commit record. It also compares the original and replaced workers
on the same final library, input and question.

The host, filesystem, installation media, process launch and Git operations
are outside the kernel. Mock API tests give no evidence of GitHub's actual
enforcement, remote runner isolation, vendor guarantees or elapsed hosted time.
Use the [private admission checklist](admission.md) before any live trial.
