# EVOLVE

EVOLVE is a compositional proof library for Rattle programs. Import a directory of
proved relations and transformations, ask what applies at a particular place,
select compatible changes, and run a linked program. The library itself uses a
Rattle program from the same collection to index rules. A project can add
knowledge locally or contribute it by pull request.

**Review checkpoint.** Start with the [technical handoff](HANDOFF.md) for
the verified code revision, evidence, trust assumptions and unresolved work.
The private publication route still needs an authorized hosted trial.

## Start locally

Use Linux x86-64-v3, Node 22, Bash, GNU coreutils, Git, jq and the Rattle kit
described in [Setup](docs/setup.md). A prepared kit works offline. No accounts,
telemetry, automatic forwarding, background search or application service are
involved in local use.

```sh
source "$HOME/.local/share/evolve-tools/env"
./evolve check
./evolve list
./evolve query examples/index.json
printf '\002\002\003\000' | ./evolve run examples/index.json | od -An -tu1
```

The last command prints `1 0 1`. It asks which of three tags can match key 2.
The first tag is 2, the second is 3 and the last is a wildcard. This is the
index worker used by EVOLVE. The exact matcher still checks every candidate.

## Use a contribution

Try a [new caller](examples/buckets/project/Bucket/operation.antt) with no
implementation. It asks for the input length modulo 31 in one byte or
two identical copies of that byte. The caller does not dictate the choice.

```sh
p=examples/buckets
./evolve verify "$p/project"
./evolve diagnose "$p/program.json" --library "$p/project"
base=(--library "$p/project" --library examples/bounds/library)
./evolve verify "$p/provider" "${base[@]}"
args=("${base[@]}" --library "$p/provider")
./evolve plan "$p/program.json" "${args[@]}"
printf abc | ./evolve run "$p/program.json" "${args[@]}" | od -An -tu1
```

The project supplies only the obligation. The default selects
[Residue](examples/buckets/provider/Residue/body.rt), uses the independently
proved [Capacity](examples/bounds/library/Capacity/proof.antt) on its input
and returns `3`. No choice of a name or parameter in the application was
needed to connect these parts. Reuse the same directory convention with
absolute paths from another repository.

## Change EVOLVE's own implementation

```sh
./evolve verify examples/contribution/library
addon=(--library examples/contribution/library)
./evolve query examples/index.json "${addon[@]}"
./evolve plan examples/contribution/program.json "${addon[@]}"
./evolve check "${addon[@]}" --index examples/contribution/steps.json
```

The first query exposes a decomposition called `Factor`. The plan replaces
the worker with `Substitute` followed by `Compare`. The final command uses this
decomposition for EVOLVE's own discovery. Compare its `engine` and `table`
digests with the first check using the same library and no `--index`. One names
the executable, the other names the resulting index.

Two more contributors can now build on that intermediate. The first
publishes [a joint guarantee](examples/accumulate/knowledge/Normalized).
It proves that normalization preserves length and that two comparisons
agree on the result. The second [reuses the comparison](examples/accumulate/reuse/Recycle)
at any site carrying that evidence.

```sh
./evolve verify examples/accumulate/knowledge "${addon[@]}"
more=("${addon[@]}" --library examples/accumulate/knowledge)
./evolve verify examples/accumulate/reuse "${more[@]}"
all=("${more[@]}" --library examples/accumulate/reuse)
./evolve query examples/contribution/program.json "${all[@]}"
./evolve check "${all[@]}" --index examples/accumulate/steps.json
```

This selection runs `Substitute` and then `Postings`. The second step
requires `Aligned` on its actual input. Moving the comparison to an
unrelated wire loses that permission to substitute. The
[Git rehearsal](tests/rehearse.mjs) applies these as separate additions
and reopens each merged tree from a fresh store. It uses local Git,
real verification and a simulated GitHub API.

## Accumulate knowledge across projects

The letters example has three independent source directories. The first
publishes a monolith and its decomposition. The second adds parameterized
alternatives. The third contributes a joint theorem without changing code.

```sh
base=(--library examples/letters/base --library examples/letters/library)
full=("${base[@]}" --library examples/letters/knowledge)
./evolve query examples/letters/at-site.json "${base[@]}"
./evolve query examples/letters/at-site.json "${full[@]}"
./evolve query examples/letters/combined.json "${full[@]}" --where examples/letters/Limit.antt \
  | jq '[.alternatives[] | [.steps[].params[]]]'
printf 'Hello' | ./evolve run examples/letters/combined.json "${full[@]}"
```

Look for `Pack` at wire 1. It needs the `Marked` property on its actual input.
The second query finds the proof and the third retains six legal parameter
pairs. The executable writes `ABHello`. A shared observer in
[shared.json](examples/letters/shared.json) prevents a fusion that would lose
its input. [twins.json](examples/letters/twins.json) changes just one of two
uses. [default.json](examples/letters/default.json) demonstrates an abstract
request with a dead end. Pass `--grants examples/letters/grants.json` to allow
its working realization.

## Reuse a proof or a checked component

```sh
./evolve derive examples/property/question.json --library examples/property/library
printf HELLO | ./evolve run examples/caller/program.json "${base[@]}" --client examples/caller
```

The first question asks whether concatenation is order-sensitive,
associative and commutative. The installed theorems establish the first two.
The second command runs a Rattle client that proves the input conditions
of a selected component before it calls the component. It writes `ABHELLO`.
The [use guide](docs/use.md) also shows how to export an AnTT search space,
consume intermediate values and restore an installation.

## Where to look

- [Using the library](docs/use.md) covers the wire and search interfaces.
- [Contributing](CONTRIBUTING.md) describes packages, proofs and admission.
- [Formal contract](SPEC.md) describes the judgments and their limits.
- [Review record](docs/audit.md) separates checked claims, tests and assumptions.
- [Private automation](docs/admission.md) describes the operator's controls.

EVOLVE is distributed under [Apache 2.0](LICENSE.md).
