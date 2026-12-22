# EVOLVE mathematical contract

A contributor proves a family of implications once. An application supplies a
particular subject, its assumptions and its observations. An authorized execution
must discharge the original obligation on **every** promised input. A demonstration
on one input can test a linkage claim but cannot discharge that obligation.

## What a statement means

[Model](framework/kernel/Model.antt) interprets an atom `(k,p,ports)` in a
world `w` at a state `s` as the type `w k p (map s ports)`. Here `k` is a
stable natural key, `p` is a list of natural parameters and `s` assigns a
value to each wire. `All w s g` is the conjunction of a list of such atoms
at **one** state. Both argument and wire order matter. A repeated wire
denotes one value in all its positions. A property can relate several
programs, values, conditions or histories. An empty wire list is allowed for
a logical proposition of arity zero.

A law is an AnTT type family. Quantification, invariants, dependent types,
relations with more than one possible result and functions inside the law are
available to the author. EVOLVE discovers declared applications. It does not
synthesize arbitrary AnTT proofs or inspect a compiled body to infer its parts.

`Value` is a list of naturals. In the executable interface values are byte
vectors and native configuration arguments fit in unsigned 64-bit words.
Logical parameters, including the big-endian ASCII encoding of a package name,
are natural numbers. [Encoding](framework/kernel/Encoding.antt) defines
`Codec A` with range and round-trip proofs. `distinct` establishes injectivity.
`realize` and `compose` connect wire relations to typed observations. A caller
chooses encodings and explains any real resources or external behavior they
represent. Numeric wire identities alone confer no ownership.

## Open vocabulary and extension

[Hierarchy](framework/kernel/Hierarchy.antt) gives ordinary laws rank zero.
A higher-order property at level `n` has rank `n+1`. For a particular
parameter vector the property supplies the ordered references available to
its predicate. Each must be defined in an earlier layer. The lower view is
restricted to these names, recursively. Include the lower dependencies a
nested proposition needs. A property quantifying over a class can therefore
have a different truth value in a larger explicitly supplied scope while its
old application retains its meaning.

For example, [HasMember](examples/classes/scope/HasMember) asks whether a
class has a member in the provided vocabulary. The scope containing only
`Associative` has no operation in it. Adding `Concatenate` to that scope
gives a witness. Installing further operations leaves the two answers intact.
The generic [Swap](library/Swap) rule has a variable subject. A new
commutativity proof for an operation enables the rule on its occurrences.
Two members remain different operations.

The host generates a previous vocabulary from the unchanged package files
and the proposed vocabulary from the union. Declaration checking first
excludes the assembled registry. `Admission.addition` checks inclusion of
the old keys and equality of their declarations. `Hierarchy.isolated` gives
equality of restricted definitions. `Hierarchy.extends` and
`Admission.preserves` give equality of the old and new positive meanings
for any earlier defined key and parameters whose declared references were
present before. A previously absent reference is outside this statement.
`Checked.checked` rechecks all installed rule proofs in the resulting world.
A proof that depends on the presentation of the whole catalog can still
obstruct an addition. It cannot silently become an accepted false theorem.

The reserved key zero names an explicit denial. It requires a defined subject
and a proof that its proposition implies the empty type. `Hierarchy.contrary`
proves incompatibility with the opposite claim at the same valuation.
A failed search for a fact provides no such proof. Given inconsistent
hypotheses a hypothetical answer can contain a fact and its denial.
The caller must separately supply a real instance of those hypotheses.

## One rule judgment

Instantiate the rule at parameters `p`. Let `N` be its requirements,
`A` its offered implementation, `B` its conclusions and `H` the local
names of its private witnesses. [Model.Sound](framework/kernel/Model.antt)
requires the following.

```text
∀ p s. guard(p) = true
     → All w s N
     → All w s A
     → ∃ old. All w (patch H old s) B
```

The patch takes values on `H` from `old` and every other value from `s`.
The proof applies to all parameter vectors satisfying the guard. Defaults
and candidate lists guide instantiation and supply no proof assumptions.

- With an empty `after`, a rule adds joint conclusions from premises.
  It may bind existential witnesses in `hide`. The [ticket theorem](examples/tickets/split/Split)
  has two such witnesses and three conclusions.
- A replacement describes a present fragment in `before` and a proposed
  implementation in `after`. Proving that the latter implies the former is
  the required direction. It can introduce fresh outputs and hide old ones.
- Interchange requires both directions under the actual observations and
  conditions. Neither a shared permissive contract nor membership in a class
  proves an equality. [Family.Includes](framework/kernel/Family.antt) carries an
  embedding, selected domain, rights, input conditions and equivalence.
  `chain` restricts the composed domain. `Strict` additionally supplies a
  valid setting and an inhabited, accessible example. It separates that
  setting from every earlier one on accessible inputs, including the
  peer's call requirements for an executable comparison. `additional`
  rules out coverage by any earlier setting. Existing keys remain distinct.

[Shape](framework/kernel/Shape.antt) checks declared signatures, slots and
port discipline. [Network](framework/kernel/Network.antt) checks instantiated
forms. An executable graph is finite and acyclic, starts at input zero, has
one producer for each other wire and exposes every observation. Each body
can itself have total loops or recursion. A process can call a graph
repeatedly to implement a longer interaction.

## Evidence and context

[Closure](framework/kernel/Closure.antt) starts with hypotheses and a set of
public names. Every extension carries a proof of `Refines` from the initial
facts, and a proof that declared argument and port domains are preserved.
A step needs its grant, guard and premises. It cannot start a proof by
assuming its own result. Cyclic implications are harmless without premises.
A rule with hidden conclusions introduces private names fresh for the
context, goals and caller bindings when no joint witness already exists.
Matching a pair of conclusions has to use the same witnesses.
`project` exposes facts on public names with a proof of `Consequence`.
`witnessesFor` exposes any requested subset inside a shared existential
context. An existential match supplies no new runtime wire.

A reported fixed point satisfies all authorized, well-formed, grounded
triggers of the stated scope. [Saturation.Closed](framework/kernel/Saturation.antt)
describes closure under direct conclusions and joint witnesses.
`Entails` asks that every such finite extension of the hypotheses cover the
requested public conclusions. `fixed` shows the returned internal facts form
one such extension when saturation is reported. `established` shows that
the evidence used for selection then suffices. A direct positive derivation
can be used earlier. The implementation replays the relevant proof steps and
checks their coverage before using the reduced evidence. It keeps the full
evidence when needed. Neither saturation nor this entailment notion states
completeness for all true propositions of AnTT.

For a change, remove the matched producers, insert the new rows and
recompute the premises on the resulting context and unchanged caller
domain. [Cut.cut](framework/kernel/Cut.antt) checks that the replacement
is present, the premises follow there, the inverse substitution respects
aliases, the hidden names are absent from retained uses and observations,
and the original context is accounted for. Its result is the following.

```text
Refines w visible old new =
  ∀ s. All w s new → ∃ t. All w t old ∧ (∀ i ∈ visible. t(i) = s(i))
```

[Select.successor](framework/kernel/Select.antt) composes this with the
proof already held by the plan. A subsequent match can reach inside an
exposed decomposition or cross its boundary. An old execution need not run
to reconstruct a logical witness. An exported intermediate or a retained
consumer can prevent the same fusion.

## Discovery and completion

There are distinct questions about a pattern, the concrete instances of it,
a contextual change, a complete program, an operator grant and an installed
image. The host elaborates the subject once for a question and evaluates
the definitions below. Structural outlines can include impossible choices.

| Statement | Reach |
| --- | --- |
| [Relation.answers](framework/kernel/Relation.antt) | For any assignments to the parameter and wire variables, a compatible match occurs iff the initial bindings agree and each instantiated row occurs in the graph. The latter judgment uses equality and graph membership. |
| [Inquiry.advertised](framework/kernel/Inquiry.antt) | For each proposed instance of one rule, any common binding satisfying all requested rows in its conclusions is shown by backward discovery. A proposal can still have missing premises or a false guard. |
| [Match.sameOffers and sameInstances](framework/kernel/Match.antt) | Any checked filter gives identical ordered rewrite and proof instances. Equal keys and variable heads must pass. Extra hits require the exact matcher. |
| [Enumeration.reaches and advertised](framework/kernel/Enumeration.antt) | Declared candidate vectors and compatible links are enumerated. An occurrence satisfying site, binding and request restrictions reaches inspection, even if a premise fails. |
| [Assignments.respects](framework/kernel/Assignments.antt) | Every member of a specialized family respects the original joint constraints and the complete vector of supplied values. |
| [Project.covered and exhaustive](framework/kernel/Project.antt) | For a closed caller domain every valid point occurs, and the selector finds a point iff a valid one yields a complete plan. `sameDefault` certifies the optional Rattle resolver against the same first viable point. |
| [Orders.enumerated and correct](framework/kernel/Orders.antt) | The enumerator covers precisely the dependency-respecting linear orders. `delivered` proves the chosen order also passes the caller policy and prerequisites. |
| [Coverage.supported and realized](framework/kernel/Coverage.antt) | Within the given depth, success is equivalent to reachability from an allowed replay through selected changes. A successful result is complete. |
| [Contract.deliversDefault](framework/kernel/Contract.antt) | A construction specified by row occurrences, declared groundings, actual contextual conditions, evidence, rights and a feasible terminal schedule yields a result. This witness does not assume a successful search. |
| [Contract.eventual](framework/kernel/Contract.antt) | A finite construction of `k` further changes guarantees success at every depth at least `k` for the specified proof scope. |
| [Limits.noLongerRoute](framework/kernel/Limits.antt) | At a closed depth frontier, increasing depth alone cannot turn a miss into success with the other inputs fixed. |

`Construction` recursively applies one change to a graph, its supply of
fresh names and the list of parameter vectors chosen so far. Its last
argument describes what must hold at the end of the changes. `Supported`
uses it twice. The requested prefix must pass the joint restriction. Its
continuation is another construction, this time with unrestricted requests
and a complete schedule as its final obligation. `follows` proves each
construction is represented in actual replay.

A supported default needs an admissible root, a consistent caller setting,
jointly permitted requests and a finite construction as above. The terminal
schedule must use supplied bodies, supported machine arguments and current
rights. Its input evidence must follow from the domain and earlier calls.
The definition allows completed proof scopes and earlier direct proofs.
It does not assume a working program merely from a mathematical specification.

`choices` enumerates the listed points. `inferred` takes a binding or active
arguments and hints. `openFrom` supplies a default and hints, without a lower
bound. `guided` computes dependent defaults from the bindings and local
graph. Exact points can be supplied directly. A searcher's restriction can
discard combinations but cannot grant a capability, create a fact or narrow
the promised input domain. `finite` describes the absence of unbound open
slots in the rules. `closed` concerns the caller settings. `saturated`
concerns the evidence computed at one scope. These flags are independent.

A query is bounded by its stated candidate policy, proof sweeps and
construction depth. Exhausting a finite domain differs from proving a
negative proposition. `deepen` can enlarge the evidence and construction
budgets. It cannot guess all values of an open domain or decide whether an
unbounded generative theory eventually stops. A program with only cyclic
expansions may never finish deepening. The API also exports symbolic point
tests. Explicit enumeration can take exponential time and space. Physical
resource failures do not imply mathematical impossibility.

## Execution

[Input.justify](framework/kernel/Input.antt) establishes the preconditions
at each scheduled call. The caller can add a total schedule decision with a
proof of equivalence to the desired obligation. The generated `Run.permission`
applies it to the actual order. [Release.observe](framework/kernel/Release.antt)
connects that realization to the original graph in two witnessing states
with the same ordered exports, including repetitions.

The [linker](framework/host/link.mjs) generates a checked program per
selection. `Answer.agrees` relates the re-encoded receipt data to the
actual plan report, including the proof traces. `Run.exactSchedule` relates
the generated schedule to the selected graph. `Run.certify` takes the
actual postconditions of its calls to the caller's joint observation.
Rattle proves totality, call permissions and return obligations for the
body wrappers and assembly. Each native unit emits its key, actual arguments
and wire tags into the audit log. [Execution.Recorded](framework/kernel/Execution.antt)
requires decoding that log to the selected ordered graph and an export marker.
The log concerns the checked boundary calls. It does not describe internal
instructions or unmodeled I/O.

`audit` returns the result, exports and log. `observe` and `assemble`
project those results. The process interface proves success on the
declared input domain or status two with empty output and a proof of
rejection. A proof-requiring component instead needs a checked client.
`drive` processes a finite event list in order and stops on the first failed
input check. [History](framework/kernel/History.antt) transports each step to
the original obligation, proves the progress bound and lifts state invariants.
A custom main is responsible for its own calls, effects and I/O.

On an additive upgrade [Continuity](framework/kernel/Continuity.antt)
transports facts and refinements under equality of the relevant meanings.
The upgrade checks the earlier root and input domain and proves
`Run.previousCaller` and `Run.previousExports`. It does not prove a state
conversion between two unrelated applications.

## Admission and trust

Truth alone does not establish usefulness. [Gain](framework/kernel/Gain.antt)
requires a constructive gain on a real subject. [Separation](framework/kernel/Separation.antt)
requires a model satisfying every other declared rule while refuting the
claimed consequence or contextual change. That rules out obtaining the
same result by composing those rule laws. It is a sufficient and conservative
test in this calculus. It does not classify all equivalent algorithms.
See the [contributor guide](CONTRIBUTING.md) for the separate meaning, property,
recipe, first realization and measured gain obligations.

The host's interpretation of files and options, creation of AnTT declarations,
presentation of answers, invocation of tools, grant authority and process
management remain outside the mathematical proof. The toolchain includes
AnTT's native natural-number extension, Rattle's proof and code generation,
the installed kit and target runtime. Operators supply trusted storage, OS
isolation, resource limits and any actual external capabilities. A proof about
encoded events cannot guarantee that a remote service performed them.
[The evidence map](docs/audit.md) distinguishes checked statements from
observed host behavior and the separate conditions for live publication.
