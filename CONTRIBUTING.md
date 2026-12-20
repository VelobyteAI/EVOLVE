# Contribute to EVOLVE

Choose the path that matches the change.

| Change | Where to put it | How it lands |
| --- | --- | --- |
| Rewrite, decomposition, equivalence or specialization | New generated JSON files directly in `library/` | [Automatic admission](docs/merging.md) checks each addition and the complete proposed tree. |
| New primitive, provider, proof rule, test, tool, documentation, policy or workflow | A separate framework PR | The framework requires human review. |

EVOLVE uses [Apache 2.0](LICENSE.md). Direct PRs require no additional agreement, PR marker, Velobyte account or measurement sharing. [Automatic sharing](docs/community.md) is optional.

## Prepare an addition

Use a clean checkout of the target base. Install with `python3 -m pip install .` from the repository root. To run directly from source, run `make recorder` and substitute `PYTHONPATH=framework:build/recorder python3 -m evolve` for `evolve`. The explicit `--packages library` reads the current checkout. Keep the base directory unchanged while checking a proposal.

```sh
work="$(mktemp -d)"
evolve --packages library list
evolve --packages library match prefill --pending
evolve --packages library inspect prefill.blocks
```

Read the existing domains and prerequisites. A useful proposal might expose a previously fixed choice, factor a shared component or prove that a historical implementation belongs to a wider family. Choose the smallest batch that demonstrates the gain.

### Example of a wider domain

For this local exercise, save the following as `$work/window.json`. The bundled `prefill.blocks` offers four sizes. This family accepts any integral window from 64 through 4,096 tokens. The declared trial compares its default with the original default on one synthetic request.

```json
{
  "kind": "rewrite",
  "name": "prefill.window",
  "match": ["prefill"],
  "parameters": {
    "tokens": {"min": 64, "max": 4096, "default": 3000},
    "mode": {"choices": ["fused", "direct"], "default": "fused"}
  },
  "plan": [
    {"op": "ingest", "args": {"tokens": "$tokens", "mode": "$mode"}}
  ],
  "trial": {
    "baseline": "sha256:154f4bf0e2561597433a728d8551d995668c30a0c7b6ad6ae91e5b0e08896f32",
    "baseline_parameters": {},
    "parameters": {},
    "workload": {"batch": 1, "prompt": 8192},
    "objective": "prompt_steps"
  }
}
```

```sh
evolve --packages library package "$work/window.json" --out "$work/batch"
evolve --packages library check --admission "$work"/batch/*.json
```

`package` validates one declaration, formats it and prints its ID. `check --admission` checks the whole batch for a gain. A successful result with `formal: null` is only a preflight. Here `prompt_steps` predicts three host-issued rows instead of four. Measure time and memory separately on the chosen callable.

### Preserve the original implementation

Save the second declaration as `$work/map.json`. Its `right` is the ID of the exact example above. Use the ID printed by `package` if you change the family. The map multiplies each historical block count by 64 and preserves the mode.

```json
{
  "kind": "specialize",
  "left": "sha256:154f4bf0e2561597433a728d8551d995668c30a0c7b6ad6ae91e5b0e08896f32",
  "right": "sha256:9d075e935cf75155494e41a1cadd756c876f2596d8571df25d77360a1a9dcdfd",
  "map": {"tokens": ["mul", 64, "$blocks"], "mode": "$choice"}
}
```

Package dependencies first. Make a temporary view containing the base and every dependency of the next record. Keep only new files in the batch.

```sh
cp -R library "$work/view"
cp "$work"/batch/*.json "$work/view/"
evolve --packages "$work/view" package "$work/map.json" --out "$work/batch"
evolve --packages library check --admission "$work"/batch/*.json
cp "$work"/batch/*.json "$work/view/"
evolve --packages "$work/view" inspect prefill.fixed
evolve --packages "$work/view" match prefill --fact assigned
```

The batch should report `generalize` and `specialize`. The earlier `prefill.fixed` request still resolves to 512 tokens in direct mode. A new request for `prefill.window` defaults to 3,000 in fused mode. Both are discoverable together as soon as a reader opens the new snapshot.

### Verify the batch

With the [proof tools](docs/verification.md) and EVOLVE installed, run the combined proof and reference exercise. Use a fresh directory for evidence. The example benchmark uses the assembled view and the local CPU reference callable.

```sh
evolve --packages library check --admission --formal --reference-test \
  --proof-out "$work/evidence" "$work"/batch/*.json
evolve --packages "$work/view" benchmark --context 16384 --limit 128 \
  --trial prefill.window --trials 1
```

Look for `observed_prompt_steps` equal to `[4, 3]`. The exercise illustrates the submission format. Use your own original additions for a PR.

## Open a library PR

1. Refresh the branch against `main`. Repeat the batch checks against the refreshed clean base. Resolve overlapping work through search.
2. Copy only the generated files from the batch into `library/`. Keep each original filename and byte sequence. A PR can add up to 32 regular files, each at most 64 KiB, totaling at most 256 KiB.
3. Run `make lint`. Check the proposed diff for additions only. Leave drafts, prompts, model files, measurements, credentials, profiler output and proof artifacts outside Git. Source and declarations must be comment-free.
4. Mark the PR ready. CI binds the result to a specific base and candidate. A concurrent merge may require another refresh. See [verification budgets](docs/verification.md#inspect-a-proposed-addition).

## Earn admission

Each object must add something. The checker accepts new guarded equivalences between existing nodes, total specializations, strict domain extensions with a new point, independent component boundaries exhibited by a decomposition, and checked combinations of multiple families. A standalone new implementation needs a legal baseline and a demonstrated capability or structural resource improvement. Mere renaming, unreachable controls, unrelated padding and existing realizations under stricter premises do not qualify.

## Express a family

A rewrite identifies a nonempty ordered region through `match`. The bundled token service uses `route`, `prefill`, `handoff` and `decode`. Each plan step is either an approved primitive call with `op` or a `use` of an existing family's full sha256 ID, and a complete `args` mapping. Only the framework can introduce new trusted effects. A provider can expose a different basis to the same library API.

* Names start with a lowercase letter and contain lowercase letters, digits, dots, underscores and hyphens. Names are discovery conveniences. Persistent references are content IDs.
* Each parameter has a default and either homogeneous `choices` (integer, Boolean or symbol) or inclusive integer `min`, `max` and optional positive `step`. Model fractional settings using declared integer units. A binding must satisfy every expression in `where`.
* Use `"$name"` to reference a parameter. Prefix expressions support `add`, `sub`, multiplication by a constant, `div` and `mod` by a positive constant, `min`, `max`, `lt`, `le`, `eq`, `ne`, `all`, `any` and ternary `if`. New trusted operations, imports and build actions require framework review.
* `requires` adds ambient premises known to the basis. Predecessor guarantees come from the exact prior transition. Inspect `match` to see missing facts. Discovery alone cannot authorize an application.
* Every free parameter must change some compiled argument. If the default does not demonstrate this, give `witnesses` mapping that parameter name to two legal partial bindings varying only it. Unspecified entries take their declared defaults.
* An optional `trial` gives a baseline hash, `parameters` and `baseline_parameters`, a nonempty `workload` of positive integer dimensions and an `objective` of `adaptive`, `prompt_steps`, `latency`, `throughput`, `memory` or `transfers`. A `prompt_steps` comparison uses exactly `batch` and `prompt` on the stock prefill region. An `adaptive` witness demonstrates distinct decisions for operating points with the same static choice. The remaining objectives require independent evaluation.

A `specialize` record has `left` (historical family), `right` (general family), and an explicit `map` from each new parameter name to an expression over the old parameters. Each old binding must reproduce its concrete calls. A lookup uses old defaults before applying each map. Maps cannot impose new prerequisites, lose output guarantees, cycle or conflict.

An `equal` record connects two compatible families using `left` and `right`. Optional `when` facts scope the equality. The checker permits only equal visible arguments under the primitive's observation law. Equivalent constructions retain separate runnable identities. Equality does not erase evidence or act as a global substitution for a specialization.

## Supply a checked decision program

A primitive with selectable work or destinations can carry a `rattle` field. Define `inputs` mapping local names to unsigned control expressions. Supply `body` as a list of nonempty lines. `evolve package` strips leading and trailing ASCII spaces in source lines before computing the content ID. Submit the generated file unchanged. Optional `functions` declare earlier pure helpers with `name`, `arguments`, `body` and `ensures`. Write helper guarantees as comparisons over unsigned literals, arguments and `result`. Use `+`, `-`, `*`, `&&`, `->` and parentheses to combine them. For example, a minimum can promise `(result <= a) && (result <= b) && (a <= b -> result == a) && (b <= a -> result == b)`. EVOLVE generates the proof driver and all executable identifiers. Handwritten proof terms, macros, imports, dependencies and foreign calls are outside this interface. Arithmetic uses unsigned 64-bit values. Terms can use immutable bindings, local helper calls, arithmetic, comparisons, conditionals and Boolean operators. The compiler owns the function signature, required bound and entry point. Keep definitions small and use every parameter.

A work decision returns a positive integer bounded by both `remaining` and `budget`. These are the outstanding work and grant ceiling. `pressure` counts rows in the batch. `position` is the ticket’s committed token offset plus one. Each request starts at position one.

A destination decision gets the number of eligible destinations as both bounds. The result indexes the ordered choices starting at one. The existing policy supplies the first choice. Placement passes the prompt length as `position`. Migration excludes the source and passes the committed token count. `pressure` counts active requests at that scope.

### Example of an adaptive decision

Save this independent exercise as `$work/decision.json`. It keeps the same static grant as `generation`. A selectable threshold changes the requested grant with position. This demonstrates an additional behavior. A faster result still requires measurement.

```json
{
  "kind": "rewrite",
  "name": "generation.by_position",
  "match": ["decode"],
  "parameters": {
    "threshold": {"min": 1, "max": 8192, "default": 1024}
  },
  "plan": [
    {
      "op": "advance",
      "args": {"quantum": 4},
      "rattle": {
        "inputs": {"cut": "$threshold"},
        "body": ["if position > cut && budget > 1 && remaining > 1 { 2 } else { 1 }"]
      }
    }
  ],
  "trial": {
    "objective": "adaptive",
    "baseline": "sha256:d103237840442aef16de874ed473e89188892d6b60b8b6833083482bf987bc29",
    "baseline_parameters": {"grant": 4},
    "parameters": {},
    "workload": {
      "points": [
        {"remaining": 4, "position": 128, "pressure": 1, "result": 1},
        {"remaining": 4, "position": 4096, "pressure": 1, "result": 2}
      ],
      "alternatives": {"threshold": 8192}
    }
  }
}
```

Use two to sixteen distinct operating points. At least two decisions must differ where the static implementation would make the same choice. For a direct or single-row work step set `pressure` to one. `alternatives` gives a different legal value for one parameter that changes at least one decision while the others remain fixed. Here, raising the threshold to 8,192 changes the second decision from two to one.

```sh
evolve --packages library package "$work/decision.json" --out "$work/decision"
evolve --packages library check --admission "$work"/decision/*.json
evolve --packages library check --admission --formal --reference-test \
  --proof-out "$work/decision-proof" "$work"/decision/*.json
```

Check `reference.programs.by_program` for the compiled program’s witness and execution counts. Set `BUNDLE_ID` to the verified `formal.programs_id` in the result. To measure this binding, run the following with the same base and program bundle. Repeat `--candidate` once per file for larger batches.

```sh
evolve --packages library benchmark --trial generation.by_position \
  --candidate "$work"/decision/*.json --programs "$work/decision-proof/rattle" \
  --programs-id "$BUNDLE_ID" --prompt '[1,2,3]' --limit 32 --concurrency 4 --trials 1
```

The library lists decision programs even when you have no executable bundle. Automatic trials skip unavailable programs before selecting plans. Explicit plans, comparison trials and deployment grids still require every referenced program. A supplied bundle with invalid evidence stops the run.

Use representative workloads to evaluate candidates for deployment. The benchmark measures the work actually completed, which can be smaller than the grant.

## Work offline

For a private local store, check `evolve community status` first. A profile with automatic contributions enabled also submits eligible additions on `publish`. Use `evolve --store PATH list` to obtain the initial ID and `evolve --store PATH publish --base ID --bootstrap` to load the bundled records. For a new addition, `evolve --store PATH publish --base ID proposal/*.json` checks it against that head. A concurrent update refuses publication. Export a complete release or [sync an incremental revision](docs/community.md#receive-library-updates).
