# Contribute a construction

Use the same repository and PR process for both kinds of work. The framework includes the admission rules, tests, basis, providers, compilers, automation and formal definitions. A maintainer must review changes to any of those. Only additions of immutable data under `verified_serving/contributions/` qualify for automatic library admission. The [automatic merge workflow](docs/merging.md) rechecks the exact contribution on the protected base. Keep your branch up to date and mark it ready for review.

## Try a local contribution

Create a draft outside the contribution directory. This prefill family uses a block count multiplied by 16 as its physical chunk size. Its range and mode are discovered automatically.

```json
{
  "kind": "rewrite",
  "name": "prefill.vector16",
  "match": ["prefill"],
  "parameters": {
    "tiles": {"min": 1, "max": 1024, "default": 48},
    "wide": {"choices": [false, true], "default": false}
  },
  "where": [["le", "$tiles", 1024]],
  "plan": [
    {"op": "ingest", "args": {
      "tokens": ["mul", 16, "$tiles"],
      "mode": ["if", "$wide", "fused", "direct"]
    }}
  ],
  "trial": {
    "baseline": "sha256:4faae1b177e48710062a51d23402bca4623fc0c8b3a343c6a91a6c4c521f3f7a",
    "baseline_parameters": {},
    "parameters": {"tiles": 48, "wide": false},
    "workload": {"batch": 1, "prompt": 2048},
    "objective": "prompt_steps"
  }
}
```

From the repository root, write the draft to `/tmp/vector16.json` and run the following.

```sh
candidate=$(mktemp -d)
python3 -m verified_serving package /tmp/vector16.json --out "$candidate"
python3 -m verified_serving check --formal --reference-test --admission "$candidate"/*.json
python3 -m verified_serving benchmark --trial prefill.vector16 --candidate "$candidate"/*.json --trials 5
cp -n "$candidate"/*.json verified_serving/contributions/
python3 -m verified_serving inspect prefill.vector16
```

The selected 768-token chunk takes three prefill rows per 2048-token prompt. The historical 512-token baseline takes four. Neither timing nor device memory is inferred from this count.

The optional trial uses the same surrounding plan, providers and inputs for the two declared points. It rotates their order after each round, compares all returned tokens and checks the issued prompt rows against the declared formula. The runner accepts a workload with just `batch` and `prompt` dimensions. By default it generates a deterministic synthetic token sequence of the declared length and decodes eight tokens. Supply a matching `--prompt` and set `--limit` to evaluate your own data. Each timed batch is bounded by `--token-budget` (65,536 input plus requested output tokens by default) and the operator's model context. The operator selects all providers and replica settings. Keep the report local. A trial can hash private inputs.

If you save a plan for a new entry, supply the same complete catalogue on replay. A formal check and an empirical timing are separate results. Neither activates a plan.

Review the one generated JSON file before submitting. This CLI never uploads work. Do not include model inputs, weights, private workloads or credentials. When working from an installed wheel, use `--packages PATH` before the subcommand to select the **complete** edited catalogue.

## Express a family

A rewrite identifies a nonempty ordered region through `match`. The reference basis exposes `route`, `prefill`, `handoff` and `decode`. Each plan step is either an approved primitive call with `op` or a `use` of an existing family's full sha256 ID, and a complete `args` mapping. Only the framework can introduce new trusted effects. A provider can expose a different basis to the same library API.

* Names start with a lowercase letter and contain lowercase letters, digits, dots, underscores and hyphens. Names are discovery conveniences. Persistent references are content IDs.
* Each parameter has a default and either homogeneous `choices` (integer, Boolean or symbol) or inclusive integer `min`, `max` and optional positive `step`. Model fractional settings using declared integer units. A binding must satisfy every expression in `where`.
* Use `"$name"` to reference a parameter. Prefix expressions support `add`, `sub`, multiplication by a constant, `div` and `mod` by a positive constant, `min`, `max`, `lt`, `le`, `eq`, `ne`, `all`, `any` and ternary `if`. New code, arbitrary imports and build actions are framework changes.
* `requires` adds ambient premises known to the basis. Predecessor guarantees come from the exact prior transition. Inspect `match` to see missing facts. Discovery alone cannot authorize an application.
* Every free parameter must change some compiled argument. If the default does not demonstrate this, give `witnesses` mapping that parameter name to two legal partial bindings varying only it. Unspecified entries take their declared defaults.
* An optional `trial` gives a baseline hash, `parameters` and `baseline_parameters`, a nonempty `workload` of positive integer dimensions and an `objective` of `prompt_steps`, `latency`, `throughput`, `memory` or `transfers`. A `prompt_steps` comparison uses exactly `batch` and `prompt` on the stock prefill region. The other objectives are hypotheses for independent hardware evaluation.

A `specialize` record has `left` (historical family), `right` (general family), and an explicit `map` from each new parameter name to an expression over the old parameters. For example, `{"blocks":["div","$tokens",64],"choice":"direct"}` is valid only when every old binding yields the same concrete calls. A lookup uses old defaults before applying each map. Maps cannot impose new prerequisites, lose output guarantees, cycle or conflict.

An `equal` record connects two compatible families using `left` and `right`. Optional `when` facts scope the equality. The checker permits only equal visible arguments under the primitive's observation law. Equivalent constructions retain separate runnable identities. Equality does not erase evidence or act as a global substitution for a specialization.

## Admission and release

Each new record needs a gain. A new verified relationship between existing entries can stand alone. A specialization may introduce a wider family with a previously unselectable default, combine several existing families, or expose a new component boundary through `use`. A trial can supply a specific new point when the wider family's default is already covered. Submit the complete set of related records together. A standalone implementation needs a previously unselectable realization and a checked resource improvement for automatic approval. An existing binding under a different name or with a tighter scope earns no credit. Cases outside the supported decision procedure require review. No automatic publication can change earlier records. The [review budgets](docs/verification.md#inspect-a-proposed-addition) also limit how much data one batch and the whole contribution directory may add without review.

Use `check --formal` on the complete catalogue, or pass additional generated files to a clean baseline. The checker derives every assertion and proof command. Declaring an effect does not create one. The package grammar covers a restricted class of transformations. New primitive algorithms, interpretation rules, protocols and native code follow the human review path.

Use `--store PATH list` to obtain the empty local catalogue identity. Use `--store PATH publish --base ID --bootstrap` to publish the example library. Subsequent `publish` calls accept package file paths and the expected current snapshot. Publication rechecks the candidate and rejects concurrent changes. `export PATH` creates an offline snapshot. Import with `--snapshot PATH --expected ID` using the published ID from a trusted source.
