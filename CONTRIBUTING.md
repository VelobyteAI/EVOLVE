# Contributing to EVOLVE

Start by asking what another project will be able to prove, discover,
decompose or execute after it imports the change. The framework is protected.
A routine submission adds packages under `library/`. The licensing terms
are in [LICENSE.md](LICENSE.md). No license acknowledgement step is needed.

## Try an addition locally

Work in a separate directory while authoring. Its immediate subdirectories
are packages. Run the following Bash examples at a clean checkout root
with [the kit](docs/setup.md) loaded. Choose a new directory for each
proof export.

```sh
out=$(mktemp -d)
export EVOLVE_HOME="$out/store"
./evolve verify examples/knowledge/library --to "$out/admission" | jq '{added,proof}'
(cd "$out/admission" && "$ANTT" check --no-cache src)
./evolve derive examples/knowledge/hypotheses.json --library examples/knowledge/library
```

For a graph question, use `query` with
[query.json](examples/knowledge/query.json). For a conditional derivation,
use `derive` with [hypotheses.json](examples/knowledge/hypotheses.json).
See [Using EVOLVE](docs/use.md) for the difference. Inspect
`$out/admission/src/evolve/specs/Admission.antt` for the statements
that were checked. The `proof` digest covers the generated theory,
including the candidate and the exact prior vocabulary. The `state`
and `receipt` identify the installed library and compiled worker.

| Starting point | What to inspect |
| --- | --- |
| [Flags and FlagResult](examples/knowledge/library) | A new meaning and a theorem about a pre-existing operation without changing its code. |
| [Sensitive](examples/property/library/Sensitive) | A new property of another relation with a proof of membership and a gain witness. |
| [Factor](examples/contribution/library/Factor) | A decomposition with an intermediate that later packages can address. The sibling directories provide the two bodies. |
| [HeadTicket](examples/tickets/library/HeadTicket) | A body that consumes a previously established input fact. |
| [Split](examples/tickets/split/Split) | A theorem with private witnesses and three joint conclusions. |
| [AvailableHead](examples/tickets/wider/AvailableHead) | A wider input domain under the same output law. |
| [Repeat](examples/buckets/alternate/Repeat) | A second implementation obtained from a proof and a recipe alone. |
| [Separated](examples/separator/family/Separated) | An embedding of an older operation with strict additional coverage. |
| [FirstReady](examples/resolver/library/FirstReady) | An ordinary executable contribution used by EVOLVE itself. |
| [Associate](library/Associate) | An operation variable constrained by a property, with hidden and fresh wires. |
| [Scale](examples/families/library/Scale) | A partially inferred parameter family with an open domain and a nontrivial guard. |

`verify` expects the parent of the new packages, with earlier project roots
supplied via `--library`. Once submitted, the added packages themselves live
directly under `library/`. No edits to a registration list are needed.
Some examples such as the letters and families are local projects.
Using a project privately does not check its gain against a publication base.

## Build on someone else's work

Here a contributor defines a property of classes. Later contributors add
operations, then prove membership. An existing generic rule can now operate
on both subjects.

```sh
c=examples/classes
./evolve verify "$c/scope" | jq .added
./evolve verify "$c/operations" --library "$c/scope" | jq .added
prior=(--library "$c/scope" --library "$c/operations")
./evolve diagnose "$c/program.json" "${prior[@]}" | jq .status
./evolve verify "$c/lemmas" "${prior[@]}" | jq .added
./evolve plan "$c/program.json" "${prior[@]}" --library "$c/lemmas" |
  jq '.steps[] | {rule,at,evidence}'
```

The proof of commutativity enables `Swap`. It creates no equality between
the two subjects. [The class tests](tests/theory.test.mjs) show their
different outputs and recheck a question about the earlier vocabulary.

Here are two independent contributions on the same base. One exposes
knowledge without any program change. The other adds an implementation.

```sh
t=examples/tickets
./evolve verify "$t/library" | jq .added
./evolve verify "$t/split" --library "$t/library" | jq .added
./evolve verify "$t/wider" --library "$t/library" | jq .added
```

These witnesses were written against that comparison set. If a different
change lands first, re-establish the gain against the actual new base.

## Define the package

Use a name matching `[A-Z][A-Za-z0-9]{0,47}`. Keys are stable across sorted
inventories. Use named imports from `Rattle.evolve.specs.Keys` in rules. Operation
definitions and call preconditions use `Rattle.laws.specs.Symbols`. The generator
maps a package named `Example` to the following modules and entry points.

| File | Contract |
| --- | --- |
| `operation.antt` | `OpExample` exports `arity`, `rights`, `accepts` and `law : Law`. |
| `property.antt` | Alternative to `operation.antt`. Also exports `level` and `references` and gives `law : Predicate` access to the referenced meanings. |
| `rule.antt` | `RuleExample.rule : Rule`. A package may publish just a rule and its proof or also a new relation. |
| `proof.antt` | `ProofExample.sound : Sound world rule`. Required exactly when a rule is present. |
| `body.rt` | Total Rattle implementation `run(args: &[u64], inputs: &[Vec<u8>]) -> Vec<u8>` for an operation. |
| `requires.antt` | `PreExample.needs : Nums → Graph`. Its wire zero is the first argument of this call. Requires a body. |
| `accept.rt` | Optional Rattle `accept(args: &[u64], input: &Vec<u8>) -> bool` with an equivalence proof for a unary input condition. |
| `proofs.antt`, `invariants.antt` | Additional Rattle proof and invariant declarations for native code. |
| `gain.antt` | Checked for each new package at admission. Supplies the witnesses below. |
| `speed.json` | Optional reference to an owner-defined workload. Requires both a rule and a body. |

The exact declarations live in [Model](framework/kernel/Model.antt) and
[Hierarchy](framework/kernel/Hierarchy.antt). The application of an
operation sees `[result, input0, input1, …]`. A property of another law
can have an empty wire list. Specify how the law handles every input shape.
Do not assume the parameter enumerator enforces a guard inside a proof.
A property at level zero sees only ordinary operations. Increase the level
for properties of properties. Provide the ordered list of lower subjects
in `references`, including the subjects needed by nested predicates.
A previous statement with the same references retains its meaning on
extension. See [HasMember](examples/classes/scope/HasMember/property.antt).

The kernel, operation definitions and preconditions are in
`Rattle.laws.specs`. The world is exported by `Meanings`. Each executable
package has its own crate `unit_Example`, with `laws` as its only project
dependency. For example, see the [index invariant](library/Postings/invariants.antt).
Build cross-package computations as graphs. Only the assembly has access
to the selected units. The rule, proof and admission modules are in
`Rattle.evolve.specs`, which re-exports the world through `Catalog`.
The independent AnTT project uses exactly these module names. Declarations
must also elaborate without access to the assembled registry. This prevents
a later addition from changing an existing declaration by changing the
inventory. Use named symbols and explicit lower references.

A simple rule can use `implies` or `replace`. A template has a literal or
variable head, argument expressions and local wire numbers. `var 0` in
argument position refers to the first parameter. A wire numbered zero is
a separate, locally bound variable. A repeated variable must agree in all
matched rows. Use `fresh` for new outputs and `hide` for internal outputs
that will disappear. Multi-row rewrites must preserve all the remaining
connections. [The specification](SPEC.md) gives the implication direction
and the caller observations that survive each step.

Rattle checks generated wrappers for every supplied body. The wrapper must
be able to call the body using only its declared parameter validity, arity
and input facts. The result must establish the named law. For an input
decision both acceptance and rejection must agree with the law. Read the
actual generated `evolve/src/lib.rt`, `evolve/specs/Run.antt` and
`evolve/proofs/Lib.antt` under a build receipt when diagnosing a call.

## Demonstrate value

The protected [admission host](framework/host/admit.mjs) generates a module
that checks the following AnTT witnesses against the combined candidate.

- A new ordinary operation supplies `fresh : NewMeaning world library Key`.
  Exhibit a valid parameter point, a positive and a negative byte sample,
  and a separation from every admitted parameter point of the other
  operations of the same arity. `Accessible` requires the actual input
  prerequisites on each sample. `Offers` includes a peer body's
  prerequisites for the executable comparison. `noSpecialization` rules out
  a copy that merely narrows access. With `requires.antt` also supply
  `callable : Callable world library Key` for inhabited valid inputs.
- A new higher-order property supplies `fresh : NewProperty world library Key`.
  Positive and negative cases may use different arguments. Show a point
  distinguishing the property from each peer of the same arity. Also
  distinguish that point from every admissible parameter vector of that
  peer over the same set of referenced subjects, even if reordered or
  repeated. `noReindexing` excludes mere changes of parameter coordinates
  that preserve these subjects and the law.
- A package that supplies both a body and a rule can use
  `fresh : BodyGain world library checked Key`. Use `distinct` with a
  `NewMeaning` witness, or `realizes` to implement a previously opaque
  computation. The latter requires an old subject without a body, a
  proof that the old rules could not eliminate that obligation, an actual
  selectable route from the old subject to this body and a fully callable
  example. See [Residue](examples/buckets/provider/Residue/gain.antt).
  Both routes still owe the rule's separate usefulness proof.
- A new rule supplies `useful : Useful world library checked Key`. `learns`
  needs realizable hypotheses and a new derivation of the goal.
  `witnesses` certifies a new joint derivation with private witnesses
  under the same assumptions. `exposes` needs a realizable replacement,
  valid graphs and a selectable direct change. Each requires a separation
  proof against every other rule,
  including any siblings in the same submission. The admission scope
  includes declared rights to compare possibilities. It grants no deployment
  permission.
- A measured alternative supplies `equivalent` under
  [Objective](framework/kernel/Objective.antt) in place of `fresh`. It must
  still supply `useful` for the rule. The runner chooses both programs via
  EVOLVE, checks their actual schedules and observations, rejects identical
  images and requires improvement on the protected workload. The current
  default in [objectives.json](framework/ci/objectives.json) uses five
  alternating pairs, all faster, with a median reduction of at least one
  percent. That is a project setting and a workload-specific measurement.
  It gives no general performance guarantee.

Read [Gain](framework/kernel/Gain.antt) and
[Separation](framework/kernel/Separation.antt) for the precise types.
Supply another interpretation of the names that satisfies every other
rule but falsifies the proposed consequence or contextual refinement.
This is a countermodel for derivability. In this interpretation every old
proof step, context and composition would preserve the consequence. No
finite sequence of them could produce the witness. This is stronger than
failing to find the result within a budget.

For a new head try `unprovedHead` for facts or `undecomposed` for rewrites.
These construct the countermodel by interpreting one name as false. The
other rules must continue to hold, including generic rules with variable
heads. A contributor can instead supply a richer interpretation. The real
proof obligation still uses the actual world. This test is sufficient for
novelty relative to the rule calculus. It can be conservative when a
prior rule has a guard or a domain that makes some uses inaccessible.
Recheck witnesses after changes to the comparison set.

## Verify and submit

```sh
bash framework/ci/lint.sh
./evolve verify examples/contribution/library | jq .added
first=(--library examples/contribution/library)
./evolve verify examples/accumulate/knowledge "${first[@]}" | jq .added
second=("${first[@]}" --library examples/accumulate/knowledge)
./evolve verify examples/accumulate/reuse "${second[@]}" | jq .added
all=("${second[@]}" --library examples/accumulate/reuse)
./evolve query examples/index.json "${all[@]}" | jq '.alternatives[].options[].rule'
./evolve check "${all[@]}" --index examples/accumulate/steps.json | jq .state
```

Keep sources comment-free, with no trailing whitespace, generated binaries,
symlinks or private workloads. Test both an enabled use and a missing premise
or incompatible use. Run `bash tests/qualify.sh` on a prepared Linux host
for the full suite. Its local Git rehearsal uses bubblewrap and a throwaway
repository. There is no remote write.

For a machine-eligible PR add only new package directories. Include the
smallest reproducible graph or conditional question and the scope of any
measurements in the PR description. Keep changes to trusted rules, existing
content, control files and tests in a separate human-reviewed change.
[Private admission](docs/admission.md) describes the actual limits and
repository prerequisites.
