# EVOLVE

EVOLVE is a mathematical library for Rattle programs. A caller states an obligation.
Contributors supply meanings, conditional proofs, decompositions and implementations.
Opening those sources makes the new knowledge available to every matching occurrence,
including occurrences in older projects. The same checked definitions answer
questions, plan a realization and justify the program Rattle builds.

Start with [setup](docs/setup.md) on Linux x86-64-v3. An installed kit works
offline without an account. Local use sends nothing anywhere.

## From a new caller to two implementations

The [Bucket project](examples/buckets/project/Bucket/operation.antt) asks for
the input length modulo a number from 1 through 256. It accepts a single byte or two
identical copies. It has no code. The [program](examples/buckets/program.json)
sets the modulus to 31. It names no provider.

Run these blocks in Bash at the checkout root with the kit loaded. Use a fresh
private directory for this example.

```sh
out=$(mktemp -d)
export EVOLVE_HOME="$out/store"
p=examples/buckets
base=(--library "$p/project" --library examples/bounds/library)
./evolve verify "$p/project"
./evolve diagnose "$p/program.json" "${base[@]}" | jq '.status, .frontier[].partial.pending'
```

The pending operation is `Bucket`. A second contributor supplies
[Residue](examples/buckets/provider/Residue) and proves it meets the contract.
Its call needs a bound on the result. EVOLVE finds an earlier
[capacity theorem](examples/bounds/library/Capacity) and instantiates it
on the actual input. Save the resulting selection.

```sh
./evolve verify "$p/provider" "${base[@]}" --to "$out/admission"
one=("${base[@]}" --library "$p/provider")
./evolve plan "$p/program.json" "${one[@]}" | jq '{schedule,inputEvidence}'
./evolve pin "$p/program.json" "${one[@]}" > "$out/one.json"
printf abc | ./evolve run "$out/one.json" "${one[@]}" | od -An -tu1
```

This prints `3`. A third contributor adds [only a proof and a rule](examples/buckets/alternate/Repeat).
The rule uses the same residue twice as the ordered inputs to the existing
concatenation operation. The unchanged caller can discover both constructions.

```sh
./evolve verify "$p/alternate" "${one[@]}"
both=("${one[@]}" --library "$p/alternate")
./evolve query "$p/program.json" "${both[@]}" |
  jq '[.alternatives[].options[] | select(.runnable) | .rule]'
printf abc | ./evolve run "$out/one.json" "${both[@]}" | od -An -tu1
printf abc | ./evolve run "$p/double.json" "${both[@]}" | od -An -tu1
```

The pin still gives `3`. The new choice gives `3 3`. A caller that requires
the single-byte result cannot use the doubling rule. Try the
[directional refinement test](tests/buckets.test.mjs) to challenge that distinction.

## Use a proof independently

A theorem can establish several facts sharing private values. This question asks
for a ticket, the remaining stock and the equation that puts the stock back
together. One proof supplies the three rows.

```sh
t=examples/tickets
./evolve derive "$t/witness.json" --library "$t/library" --library "$t/split" \
  --to "$out/question" | jq '.matches'
printf abc | ./evolve run "$t/program.json" --library "$t/library" --client "$t" | od -An -tu1
```

The exported `Question.obtain` lets another proof consume a subset without
giving a private witness an executable wire. The separate [Rattle client](examples/tickets/src/main.rt)
attempts three withdrawals and writes the remaining stock followed by a status byte.
For `abc` only `0` remains. Its [ledger](examples/tickets/specs/Ledger.antt) proves
conservation for any finite withdrawal count.

## Change EVOLVE through the library

EVOLVE uses an ordinary Rattle program to prefilter matches. Open three independent
additions. The first exposes an interior. The second proves two properties of the
intermediate. The third replaces a comparison when the corresponding proof is available.

```sh
addons=(--library examples/contribution/library --library examples/accumulate/knowledge \
  --library examples/accumulate/reuse)
./evolve query examples/contribution/program.json "${addons[@]}" |
  jq '.alternatives[].options[] | select(.rule=="Recycle") | {selectable,evidence}'
./evolve check "${addons[@]}" | jq .state
./evolve check "${addons[@]}" --index examples/accumulate/steps.json | jq .state
```

The worker digest changes. Its table and the answers to discovery stay the same.
The [publication rehearsal](tests/rehearse.mjs) verifies and lands these as
three separate additions in a disposable Git repository, then reopens each
tree. It simulates GitHub responses. No hosted merge or speedup is claimed.

A separate [ordinary contribution](examples/resolver/library/FirstReady)
can perform the choice of the first feasible caller setting. It is activated
only by the operator. Its answer is checked against the complete program.

```sh
./evolve verify examples/resolver/library
./evolve build examples/resolver/program.json --library examples/families/library \
  --library examples/resolver/library --resolver examples/resolver/worker.json |
  jq '.receipt.key | {resolution,settings:.plan.settings,schedule:.plan.schedule}'
```

The two parameters have nine combinations. Only `[16,2]` satisfies the
joint constraints here. An external searcher can inspect or restrict any
combination without changing what the library knows.

## Work in another project

Use absolute paths to the `evolve` launcher and your own package roots, or import
[framework/api.mjs](framework/api.mjs) from Node.js. You can import a selected
component into a Rattle crate, keep contributions private, restore an exact
installation and prepare a replacement without activating it.

- [Guide for users and external searchers](docs/use.md)
- [Guide for contributors](CONTRIBUTING.md)
- [Mathematical contract](SPEC.md) and [evidence map](docs/audit.md)
- [Review guide](HANDOFF.md) and [private publication controls](docs/admission.md)

EVOLVE is licensed under [Apache 2.0](LICENSE.md).
