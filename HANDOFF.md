# EVOLVE technical handoff

## Checkpoint

The executable review subject is `6ad9bec8a67edcb253dc198ce52ac96973ea9bb5`
on `codex/evolve-composition`, based on `2dd2404`. Later documentation
commits accompany that subject. Use [the verification record](docs/audit.md)
to check the exact trees and scope. The old serving prototype was retired
from this branch in `893960e`. Historical references and a snapshot of the
original working files are preserved independently. No live branch,
protection, deployment or hosted approval was changed as part of this handoff.

**Ready for technical review. Hold automated submissions.** The local system
can install unfamiliar relations and verified transformations, expose
opportunities, prove conditional results, assemble executable Rattle
components, restore a pinned installation and use a contribution within its
own index. The hosted write path, general completeness beyond the stated
scope and several trust boundaries below still need review. There is no
claim of an unrestricted verified software synthesis system.

## First hour for the next agent

1. Read [the contract](SPEC.md) with [Model](framework/kernel/Model.antt)
   and [Cut](framework/kernel/Cut.antt) open. Check the direction of
   `Sound` before interpreting a rule as a replacement.
2. Load a [prepared kit](docs/setup.md). Run the main
   [use guide](docs/use.md) with an empty private store. Start with the
   letters question, once without and once with `Recognize`. Look at the
   actual absent atom on wire 2. Inspect the six joint choices, one pin
   and the `ABHello` result.
3. Read the generated `Session.antt` and `Run.antt` under the build's
   `evolve/specs`, then `evolve/src/lib.rt` and `evolve/proofs/Lib.antt`.
   Follow `observe-returns` from the call results to `Run.certify` and
   `Release.observe`. The receipt names the selected schedule and image.
4. Run `bash tests/qualify.sh` on an isolated host with the kit. Keep
   `EVOLVE_HOME` private. The local rehearsal creates its own repository
   and checks the post-squash tree and the newly used index. It makes no
   remote writes.
5. Review [the private controller](docs/admission.md) separately. Treat
   repository configuration, production credentials, any real PR, and a
   live merge as separate owner decisions.

## Where the system lives

| Responsibility | Entry points |
| --- | --- |
| File layout and subject construction | [package.mjs](framework/host/package.mjs), [session.mjs](framework/host/session.mjs). Generate `Keys`, `Catalog`, `Checked`, `Session` and optional proof questions from one combined source set. |
| Ground meaning and evidence | [Hierarchy](framework/kernel/Hierarchy.antt), [Logic](framework/kernel/Logic.antt), [Cut](framework/kernel/Cut.antt), [Closure](framework/kernel/Closure.antt). Interpret laws, instantiate a joint witness, derive consequences and transport the retained context. |
| Discovery | [Match](framework/kernel/Match.antt), [Index](framework/kernel/Index.antt), [Select](framework/kernel/Select.antt), [Assignments](framework/kernel/Assignments.antt). Candidate generation, immutable plan transitions, exact specialization and replay. |
| Coverage | [Coverage](framework/kernel/Coverage.antt), [Enumeration](framework/kernel/Enumeration.antt). Read the premises of each theorem. Many are relative to explicit operational relations. |
| Linking | [Network](framework/kernel/Network.antt), [Input](framework/kernel/Input.antt), [Release](framework/kernel/Release.antt), [link.mjs](framework/host/link.mjs), [verdict.sh](framework/toolchain/verdict.sh). Order wires, justify each call, check schedule equality and compile through Rattle. |
| External interface | [Report](framework/kernel/Report.antt) defines a concrete data tree evaluated by AnTT. [report.mjs](framework/host/report.mjs) decodes it. [cli.mjs](framework/host/cli.mjs) handles command and file I/O. |
| Installation | [engine.mjs](framework/host/engine.mjs), [artifacts.mjs](framework/host/artifacts.mjs), [bundle.mjs](framework/host/bundle.mjs), [client.mjs](framework/host/client.mjs), [live.mjs](framework/host/live.mjs). Snapshot checks, receipts, archives, separate clients, generation checks and leases. |
| Contribution gate | [Gain](framework/kernel/Gain.antt), [Objective](framework/kernel/Objective.antt), [admit.mjs](framework/host/admit.mjs), [measure.mjs](framework/host/measure.mjs), [CI](framework/ci). See [Contributing](CONTRIBUTING.md). |

## Decisions worth keeping

**Give every theorem an operational use.** One implication shape supports
both proofs of new facts and refinements. An existential witness can recover
the value of a removed internal wire. Checking visibility and every
remaining use is what permits removal. This also explains why a new proof
about a previously installed operation can enable an old transformation.

**Keep the original obligation alive.** A plan contains a refinement all
the way back to its root and domain. Calling code supplies the domain
evidence. A searcher's joint parameter predicate cannot discharge it. The
additional schedule predicate belongs to the caller and is checked on
the selected schedule. Ordered and repeated exports have a joint result
theorem. The independent export client exercises this boundary.

**Separate related, selectable, linkable and executable.** A matching
pattern can lack proof or an operator right. A legal step can lead to an
abstract component. A complete component can still require a checked
caller. Collapsing these distinctions into one availability flag would
mislead an external searcher.

**Make self-use replaceable and check its answer.** The host first selects
a Rattle `Postings` program with a universal filter to avoid circular
bootstrapping. It runs that program to compute candidate rows. The next
session checks the diagonal of the returned table, and an exact unifier
checks the candidates. The `Factor` addition changes the worker used for
real discovery. It demonstrates composability. There is no measured speed
claim for that decomposition.

**Keep deployment deliberate.** Reopening a library does not switch an
active implementation. Selection, approval, activation and rights checks
have separate interfaces. The local operator can keep an earlier generation
while work is outstanding and roll back to an authorized token.

## What remains unproved or limited

1. **Mathematical reach.** The current language represents finite graphs
   over byte-valued wires, natural parameters, ranked predicates and total
   functions. Cyclic execution, nondeterministic external services, physical
   resource ownership and progress of an unbounded process require a model
   outside this graph. A schedule predicate can express a proposed
   accounting rule. It cannot establish its fidelity to hardware by itself.
   There is no general translation from arbitrary Rattle source into a
   decomposable network.
2. **Completeness.** The proofs cover the specified primitive matching,
   active bindings, finite candidates, exact assignments and bounded paths.
   Open defaults and hints can miss legal values. `defaultExists` assumes
   reachability through selected opportunities. There is no independent
   proof that all semantically valid programs have such a path, or that a
   tool invocation will finish for every finite query. The baseline may
   enumerate an exponential product and materializes reports in memory.
3. **Accumulation and gain.** Source identity is stable by name, with
   incompatibilities rejected on rechecking. Proofs that depend on the
   whole current catalog can obstruct a later extension. Gain proofs
   compare the proposed rule with a scope omitting that rule. Direct
   graph equality does not quotient arbitrary renamings, derivation
   sequences or changes of representation. A satisfiable graph is weaker
   than a fully runnable program. No claim of complete semantic novelty
   follows. Existing gain files document historical admissions. They are
   not replayed as new submissions on every ordinary load.
4. **Implementation correspondence.** The checked core is normalized
   AnTT plus Rattle components. The host generates declarations, parses
   normal forms, passes grants, invokes the toolchain and launches bytes.
   A theorem about generated data alone cannot prove the host encoded
   the intended JSON, that every valid subject generates compilable source,
   or that the correct file was executed under a hostile filesystem. The
   Rattle implementation, native extensions, trusted kit, private cache,
   operating system and operator remain assumptions. Digests identify
   bytes. Their authority comes from the trusted origin of the digest.
5. **Actual effects.** A standalone command checks its issued record and
   current permissions before launch. A directly invoked file can bypass
   that host interface. A separately authored client controls its own I/O
   and may ignore an imported dependency. Lease state is process-local.
   The library does not prove safe state migration, distributed revocation
   or cleanup of arbitrary deferred effects after a crash.
6. **Operations.** Neither a live Graphide run nor a private merge is
   established by the local rehearsal. The controller relies on repository
   policy and runner isolation. A post-merge mismatch check is necessarily
   after the write. There is no publication authority here for forks or
   public repositories. No swarm, public distribution service, automatic
   reporting or hosted optimizer is active.

## What I would change if starting again

First I would write a small independent, declarative specification of
occurrences, observations, substitutions, supported defaults and coverage
before implementing the enumerator. I would prove both directions between
that specification and returned answers. Currently the proofs reuse some
of the same candidate and path definitions that a reviewer wants to audit.

I would make a canonical typed subject and evidence format the primary
interface from the start. The host could then pass checked data across a
smaller boundary, with explicit proofs of serialization and replay.
Generating source and parsing a printed normal form were effective for
getting a working path through Rattle. They also made host correspondence
and diagnostics harder to audit.

I would design for independently checked, explicitly versioned environment
extensions. A proof would depend on named meanings and the hypotheses it
uses. Extension stability, renaming of fresh witnesses and a precise,
owner-selected equivalence for admission would be separate proof goals.
That would reduce repeated checking and make a gain witness easier to
preserve as the library grows.

Finally I would test the host's actual publication guarantees in a
disposable authorized installation before relying on any automatic merge.
The key observation is whether the exact verified transition is the one
that becomes available to a fresh consumer, even when two proposals race.
This handoff stops at the local review checkpoint.
