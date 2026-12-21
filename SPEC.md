# EVOLVE mathematical contract

A caller supplies a graph of obligations. An installed theorem can establish
facts about that graph, justify replacing part of it, or do both. The terms
below refer to executable definitions under [framework/kernel](framework/kernel).
The [use guide](docs/use.md) describes their external representation.
[The audit](docs/audit.md) lists what still needs independent validation.

## Subjects and scope

[Model](framework/kernel/Model.antt) interprets a relation by an AnTT type
family. A state assigns a value to every wire identifier. An atom names one
relation, an ordered parameter vector and an ordered list of wires. Its truth
is the law evaluated on those parameters and the corresponding values in
that state. `All w s g` conjoins the atoms of `g` at **one** state `s`.
A single occurrence can take the same wire more than once. Two occurrences
of the same operation can have different outputs.

`Value` is a list of natural numbers. The Rattle interface supplies byte
vectors. Executable arguments are unsigned 64-bit words. Logical arguments,
including operation identifiers, are natural numbers. A law can quantify
over other types, functions, states or evidence internally. To move such a
value through the native interface a project supplies its encoding and the
proof of correspondence. The runtime makes no implicit interpretation of
a byte as a token, a resource or a request.

The generated `Catalog` supplies the world `w` and a library of operations and
rules. Keys are the big-endian natural numbers of the ASCII package names.
Renumbering the sorted inventory cannot change a key. A name collision across
roots is allowed only for identical package content.

[Hierarchy](framework/kernel/Hierarchy.antt) interprets base laws at rank zero.
A property supplies references to other laws and a predicate of their
meanings. At rank `n + 1` it must establish that all the references are
defined in earlier layers. This permits properties of properties and
overlapping classes. `stillKnown` and `preserves` concern increasing the
height for **one fixed definition environment**. A changed installation is
checked again. These two theorems do not prove that all future additions
preserve every theorem of an arbitrary prior installation.

## The rule judgment

For parameters `p` and a state `s`, instantiate the rule's templates at `p`.
Write `N` for `needs`, `A` for `after`, `B` for `before` and `H` for `hide`.
A contributor supplies `Sound w r`, which has the following logical shape.

```text
∀ p s. guard(p) = true
     → All w s N
     → All w s A
     → ∃ old. All w (patch H old s) B
```

`patch` takes the values on `H` from `old` and all others from `s`. The guard
is an arbitrary total decision on the parameters. The proof ranges over
every valuation and every parameter vector satisfying that guard. Discovery
can impose additional limits on which instances to try. A domain annotation
alone supplies no premise to the proof.

- For an implication, `A` and `H` are empty. A rule declared with
  `implies premises conclusions` adds the conclusions jointly. Future users
  can consume any subset using the same witness.
- For a replacement, `B` describes the part currently present and `A` the
  proposed implementation. The proof runs from the implementation back to
  the obligation. It may recover internal witnesses no longer materialized.
- A converse needs its own justification. A common class or a permissive
  contract does not entail equality. Two separately proved directions may
  be used wherever their respective conditions hold.

[Shape](framework/kernel/Shape.antt) checks the declarations and the local
port discipline. A rewrite has distinct local producer names on each side.
Only declared fresh outputs can be added. Only declared hidden outputs can
disappear. Operation signatures, known keys and graph shape are checked
again at the actual use. An empty `after` is the implication form.
There is no automatic extraction of subexpressions from an opaque body.

## Applying a theorem in context

[Match](framework/kernel/Match.antt) binds operation heads, parameters and
wire variables consistently across all rows. It allocates fresh wires from
a monotonically increasing counter in the plan. Repeated variables have one
binding. Different variables can coincide if the actual wiring and recovery
conditions permit it. The matcher enumerates bindings left open by the
patterns over the active wires, including input wire zero.

[Network](framework/kernel/Network.antt) requires distinct producer outputs,
a producer for every observed wire, compatible arities and accepted arguments.
It constructs a topological order starting at input zero. The selectable
program fragment is finite and acyclic. A body can itself contain proved
loops. State, event traces and failures can be carried as data. A project
with real effects must also establish how that data corresponds to its
external actions.

[Closure](framework/kernel/Closure.antt) starts with a graph and its authorized
input domain. Every addition carries a proof of `Consequence` from that
source. Before firing it checks the guard, grants and all instantiated
premises. The forward direction also works for replacements that require
no hidden witnesses. Closure without new evidence cannot bootstrap a cyclic
assumption. Backward explanations match a desired conclusion and report
possible sufficient premises. The explanation itself establishes no fact.

Use `deny` on a pattern to express a negative fact. The reserved head 0,
shown as `!`, takes the positive head followed by its arguments. The world
requires a defined positive subject and a function from its proposition
to the empty type. [Hierarchy.refutes](framework/kernel/Hierarchy.antt)
proves the incompatibility for the same valuation. Installation checks
that no contribution occupies 0. Negation uses ordinary implication,
matching, grants and support. A rejected guard only rules out that
instance. Absence from a closure never constructs a negative fact.
Conditional derivations remain conditional on the supplied hypotheses,
which callers must avoid making inconsistent.

For a candidate the implementation removes matched atoms, inserts the
replacement, and recomputes evidence on the resulting graph and the
unchanged caller domain. [Cut](framework/kernel/Cut.antt) checks that the
new context establishes the premises, the supplied replacement is present,
the inverse substitution does not capture an alias, and no hidden wire is
visible or used by a retained atom. It also checks that the replacement and
retained context account for the entire prior obligation.

The theorem `cut` yields `Refines w visible old new`.

```text
∀ s. All w s new
   → ∃ t. All w t old ∧ (∀ i ∈ visible. t(i) = s(i))
```

[Select](framework/kernel/Select.antt) starts with the identity refinement.
Every selected step composes its local cut with the plan's existing proof.
This permits a new rule to address a component exposed by a previous rule
or a group crossing an earlier decomposition. Once a plan has changed,
facts from a discarded occurrence cannot be supplied as current premises.
An unrelated occurrence remains unless the new match also selected it.

## Search and its bounds

The implementation evaluates the same AnTT definitions for reporting,
replay and release. There is no score or performance strategy in selection.

| Judgment | Actual guarantee |
| --- | --- |
| [Index.diagonal and openHead](framework/kernel/Index.antt) and [Match.sameOffers and sameInstances](framework/kernel/Match.antt) | A checked prefilter includes equal keys and wildcards. All checked filters give identical ordered lists of rewrite and proof instances. Collisions are allowed. |
| [Coverage.completeMatch and correctMatch](framework/kernel/Coverage.antt) | Membership in pattern matching corresponds to the inductive `FitsAll` relation built from one-row `fit` and shared bindings. |
| `Coverage.completeParams` and [Enumeration.reaches](framework/kernel/Enumeration.antt) | Vectors allowed by the declared candidate sets and assignments satisfying the link relation are enumerated. |
| `Enumeration.advertised` | A listed rewrite with such a match, requested sites, bindings and locks appears as an inspected opportunity. It may be conditional. |
| `Enumeration.closed` | At a reported fixed point, enabled and authorized grounded conclusions in scope are already covered. |
| `Coverage.selectable` and `replayed` | Selected opportunities and paths through them occur in advancement and replay. |
| [Assignments.respects](framework/kernel/Assignments.antt) | A plan in a specialized family has exactly the supplied vectors and satisfies the original joint predicate. |
| `Coverage.supported` and `Coverage.realized` | Selection succeeds exactly when an allowed starting plan can be completed through discovered changes within the depth bound. The resulting plan is complete. |

[Relation.answers](framework/kernel/Relation.antt) checks the unifier in both
directions. Fix any two total assignments to the numerical and wire variables.
A result compatible with them occurs in the indexed match list iff the
assignments respect the initial bindings and every pattern names a row in the
graph under those assignments. The right side uses ordinary equality,
list membership and quantification. It never calls the matcher. Facts can
be reused. A change to several producers also requires distinct occurrences.

[Contract.deliversDefault](framework/kernel/Contract.antt) starts with a
sequence of changes described by those rows, inventory membership, supplied
groundings, guards, evidence, topology, observations, rights, joint constraint
and terminal obligations. It proves that the real selector returns a result.
The witness need not assume a successful query or search path. The theorem
uses the library's grounding convention, bounded evidence closure and
schedule predicate. It does not promise to synthesize a proof that is
absent from the supplied theory or search outside the given scope.

`choices` enumerates a declared finite list. `inferred` uses a binding or
the active arguments and hints. `openFrom` supplies a default plus hints
unless an exact value is bound. An exact nonnegative point can be proposed
directly. The open default is not a lower bound. For the default and hints
there is no universal enumeration of naturals. `finite` reports whether
no unbound open slots remain in the rewrite or deduction direction.
`guided` supplies a total AnTT function of the match bindings and local graph
that can propose dependent defaults. For example
[Half](examples/families/library/Half/rule.antt) derives its candidate from
the actual tag. An exact assignment can override the defaults. The same
guard and obligations then apply. `saturated` concerns only the
particular closure under the current instantiation policy. Neither flag
implies a proof of impossibility outside that scope. Denied rights, an
unresolved premise, a rejected guard and exhausted search have different
meanings.

## Executable contract

[Input](framework/kernel/Input.antt) checks an operation's preconditions
against only its scheduled predecessors and the input domain. Local input
indices are renamed to actual wires. `justify` converts the evidence into a
proof at the call. A later consumer cannot supply evidence needed to enter
an earlier producer. A candidate can be selectable as a step while still
needing additional work.

The caller may impose a predicate on the final ordered graph. The generated
`Session.reflects` checks that its Boolean test is equivalent to the stated
proposition. The generated `Run.permission` proves that proposition for the
concrete schedule. A schedule obligation about physical resources still
needs a faithful model of those resources.

[Release](framework/kernel/Release.antt) checks the whole frontier of
allowed replays for a complete result before exploring one more layer.
An earlier cyclic branch cannot preempt a shallower complete result.
The generated certificate uses `Coverage.realized`. `Delivers` connects an accepted
input and result to both the selected and original graphs. `Joint` additionally
relates the ordered exports in the same two witnessing states, including
repeated observations. The [linker](framework/host/link.mjs) emits a
concrete schedule and a reflexivity proof of its equality to the order of
the selected graph. `Run.certify` takes the actual wire results and call
postconditions to `Release.observe`. Rattle checks the calls, obligations and
return proofs and builds the verdict executable using the pinned kit.

- `observe` requires `Accepts` and returns the primary result with all
  requested exports. `assemble` projects the primary result.
- The default `process` interface uses checked decisions equivalent to the
  requested unary input laws. Status zero carries the result contract.
  Status two carries an empty result and a proof that the input failed the
  declared domain. The outer CLI also has I/O failure cases.
- A component can instead require the Rattle caller to supply `Accepts`.
  There is no generic `process` for this case. The caller's own main and
  proof determine what it does with the component. Linking a dependency
  alone cannot prove that an arbitrary client calls it.

The host's work in reading files, constructing the subject, decoding
normal forms, invoking tools, persisting artifacts, consulting grants and
launching a process is outside these theorems. The installed Rattle and
AnTT implementations, native natural-number extension, system and operator
are trust assumptions. See [the handoff](HANDOFF.md) for the review priorities.
