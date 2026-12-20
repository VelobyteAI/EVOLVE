# Contribute to EVOLVE

A library PR adds one or more content-addressed JSON files directly under `library/`. Put changes to trusted source, semantics, tools, admission rules, tests or workflows in a separate framework PR. See [how CI decides](docs/merging.md).

## Prepare an addition

Start from an up-to-date checkout and write the draft outside the library. For example, save the following as `proposal.json`. It adds an adjustable family of chunk sizes.

```json
{
  "kind": "rewrite",
  "name": "prefill.vector16",
  "match": [
    "prefill"
  ],
  "parameters": {
    "tiles": {
      "min": 1,
      "max": 1024,
      "default": 256
    },
    "wide": {
      "choices": [
        false,
        true
      ],
      "default": true
    }
  },
  "plan": [
    {
      "op": "ingest",
      "args": {
        "tokens": [
          "mul",
          16,
          "$tiles"
        ],
        "mode": [
          "if",
          "$wide",
          "fused",
          "direct"
        ]
      }
    }
  ],
  "trial": {
    "baseline": "sha256:4faae1b177e48710062a51d23402bca4623fc0c8b3a343c6a91a6c4c521f3f7a",
    "baseline_parameters": {},
    "parameters": {
      "tiles": 256,
      "wide": true
    },
    "workload": {
      "batch": 1,
      "prompt": 8192
    },
    "objective": "prompt_steps"
  }
}
```

Check it with the same base snapshot you intend to extend. Follow [verification setup](docs/verification.md) for the checker. Use a new empty output directory so each command sees exactly the proposed batch.

```sh
evolve package proposal.json --out proposal
evolve check --admission proposal/*.json
evolve check --admission --formal --reference-test proposal/*.json
evolve benchmark --context 16384 --limit 128 --trial prefill.vector16 --candidate proposal/*.json --trials 5
evolve community terms
```

The trial compares the number of host-issued prefill rows for the declared prompt. Actual latency, throughput and memory use require measurement on the chosen callable. Keep those measurements outside Git.

For a direct PR, review the files and read the [sharing terms](framework/evolve/TERMS.md). If you agree and have the necessary rights, copy only the generated files to `library/` and add one line `EVOLVE-Terms: DIGEST` to the PR body. Replace `DIGEST` with the current `sha256:…` value from `evolve community terms`. Keep the branch up to date and mark it ready. Editing the description alone does not retry CI. After correcting missing terms, mark the draft ready or reopen the PR. This acknowledgement covers the contribution alone. For submission through a configured relay, use [optional community participation](docs/community.md).

## Earn admission

Each object must add something. The checker accepts new guarded equivalences between existing nodes, total specializations, strict domain extensions with a new point, independent component boundaries exhibited by a decomposition, and checked combinations of multiple families. A standalone new implementation needs a legal baseline and a demonstrated capability or structural resource improvement. Mere renaming, unreachable controls, unrelated padding and existing realizations under stricter premises do not qualify.

Never include prompts, model files, secrets, private results, comments or docstrings. Use `make lint` for repository policy. The server never executes a PR's build actions. The [budgets](docs/verification.md#inspect-a-proposed-addition) cover the whole batch.

## Express a family

A rewrite identifies a nonempty ordered region through `match`. The reference basis exposes `route`, `prefill`, `handoff` and `decode`. Each plan step is either an approved primitive call with `op` or a `use` of an existing family's full sha256 ID, and a complete `args` mapping. Only the framework can introduce new trusted effects. A provider can expose a different basis to the same library API.

* Names start with a lowercase letter and contain lowercase letters, digits, dots, underscores and hyphens. Names are discovery conveniences. Persistent references are content IDs.
* Each parameter has a default and either homogeneous `choices` (integer, Boolean or symbol) or inclusive integer `min`, `max` and optional positive `step`. Model fractional settings using declared integer units. A binding must satisfy every expression in `where`.
* Use `"$name"` to reference a parameter. Prefix expressions support `add`, `sub`, multiplication by a constant, `div` and `mod` by a positive constant, `min`, `max`, `lt`, `le`, `eq`, `ne`, `all`, `any` and ternary `if`. New trusted operations, imports and build actions require framework review.
* `requires` adds ambient premises known to the basis. Predecessor guarantees come from the exact prior transition. Inspect `match` to see missing facts. Discovery alone cannot authorize an application.
* Every free parameter must change some compiled argument. If the default does not demonstrate this, give `witnesses` mapping that parameter name to two legal partial bindings varying only it. Unspecified entries take their declared defaults.
* An optional `trial` gives a baseline hash, `parameters` and `baseline_parameters`, a nonempty `workload` of positive integer dimensions and an `objective` of `adaptive`, `prompt_steps`, `latency`, `throughput`, `memory` or `transfers`. A `prompt_steps` comparison uses exactly `batch` and `prompt` on the stock prefill region. An `adaptive` witness shows different decisions under two loads. The remaining objectives require independent evaluation.

A `specialize` record has `left` (historical family), `right` (general family), and an explicit `map` from each new parameter name to an expression over the old parameters. For example, `{"blocks":["div","$tokens",64],"choice":"direct"}` is valid only when every old binding yields the same concrete calls. A lookup uses old defaults before applying each map. Maps cannot impose new prerequisites, lose output guarantees, cycle or conflict.

An `equal` record connects two compatible families using `left` and `right`. Optional `when` facts scope the equality. The checker permits only equal visible arguments under the primitive's observation law. Equivalent constructions retain separate runnable identities. Equality does not erase evidence or act as a global substitution for a specialization.


## Supply a checked decision program

A primitive with selectable work or destinations can carry a `rattle` field. Define `inputs` mapping local names to unsigned control expressions. Supply `body` as a list of nonempty lines. `evolve package` strips leading and trailing ASCII spaces in source lines before computing the content ID. Submit the generated file unchanged. Optional `functions` declare earlier pure helpers with `name`, `arguments`, `body` and `ensures`. Manual `proof` terms belong in their proof slots. Arithmetic uses unsigned 64-bit values. Terms can use immutable bindings, local helper calls, arithmetic, comparisons, conditionals and Boolean operators. The compiler owns the function signature, required bound and entry point. Keep definitions small and use every parameter.

```json
{
  "inputs": {"threshold": "$threshold"},
  "body": ["if pressure > threshold && budget > 1 && remaining > 1 { 2 } else { 1 }"]
}
```

The result must lie between one and both of `remaining` and `budget`. In a work step `remaining` is the outstanding work, `budget` the grant ceiling, `pressure` the number of rows in this batch and `position` the ticket’s committed token offset plus one. The first chunk of every new request starts at position one. Later chunks use the actual offset. These coordinates never encode the rank of a request in a queue. In placement or migration the first two values are the count of eligible destinations. The result indexes the ordered eligible choices starting at one. For placement the position input is prompt length. For handoff it is the committed token count. Pressure measures the number of active requests at that scope. A transfer excludes its source. The existing policy supplies the preferred first option.

Use objective `adaptive` and compare identical static controls. Supply positive integers `remaining`, `position`, `first`, `second`, `first_result` and `second_result` in `trial.workload`. The last four fields give two increasing loads and distinct expected results. The gate checks the selected point, searches for an observable change for each program parameter, then requires those witnesses and the general bounds from Rattle. The reference exercise executes the compiled program. A new trusted effect or a language extension belongs in framework review.

An adaptive trial can also use `workload.points` for decisions driven by other input combinations. Include two to sixteen distinct operating points. At least two decisions must differ where the static implementation would make the same choice. A direct or single-row work step has pressure one. If needed, give `workload.alternatives` mapping an input parameter name to another legal value which changes the decision on one of those points. All other settings stay fixed.

```json
{
  "points": [
    {"remaining": 4, "position": 128, "pressure": 3, "result": 1},
    {"remaining": 4, "position": 4096, "pressure": 3, "result": 2}
  ],
  "alternatives": {"threshold": 8192}
}
```

For example, a route can bind `threshold` with default 1024 and use `if position > threshold && remaining > 1 && budget > 1 { 2 } else { 1 }`. Measure the checked program with `evolve benchmark --trial NAME --candidate FILE --programs DIR --programs-id DIGEST --prompt '[1,2,3]' --concurrency 4`. Supply a representative prompt and concurrency for the deployment. These measurement inputs come from the operator.

## Coordinate concurrent submissions

Keep each branch current with `main`. The verification receipt binds one base and one head. A landed contribution changes the base for other branches. Refresh each affected branch, resolve any duplicated proposals through search, and let CI recheck. Group related records into one bounded batch when possible. Each record still needs an independent gain. Submit only work covered by the contributor’s acknowledgement.

## Work offline

Use `evolve --store PATH list` to obtain the initial ID and `evolve --store PATH publish --base ID --bootstrap` to load the bundled records. For a new addition, `evolve --store PATH publish --base ID proposal/*.json` checks it against that head. A concurrent update refuses publication. Export a complete release or [sync an incremental revision](docs/community.md#receive-library-updates).
