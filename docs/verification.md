# Verify a library change or qualify an installation

Use `make verify` from the repository root with Python 3.11+, rustc and the version in `lean-toolchain` on PATH. Check the skipped-test list. For optional coverage, install the `models`, `search` and `server` extras, supply a CUDA device, and set `VS_CONTROLLER` to a separately built Rattle executable. Read the [controller build guide](../native/rattle/README.md) before enabling it.

## Interpret a formal receipt

`verified-serving check --formal` emits a JSON receipt with the snapshot and basis IDs, proof source hashes, Lean version, included records and obligation count. To check a batch against the currently selected library, add `--admission` and the new package paths. Use `--proof-out NEW_DIRECTORY` to retain the generated Lean inputs with the receipt. The checker can split a full catalogue into independent files. Automatic admission checks the additions against the checked base within a separate bounded input. Keep the source snapshot, receipt and verifier environment together. A hash identifies bytes. It cannot restore missing files or authenticate the author.

The greedy serving theorem quantifies over the supplied target transition. If two runs use the same logical target and initial state and each step and transfer satisfies its law, the outputs and final logical states agree. This includes arbitrarily wrong guesses. The callable defines the reference behavior. A new provider still has to implement that behavior. Importing a PyTorch graph does not certify its device kernels.

Rattle uses AnTT for the native policy and matcher contracts. Lean separately checks the model-independent serving theorems and generated library proofs. Read the [upstream warning](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md) before using experimental native components. CI never feeds contributor code to Rattle.

| Checked statement | Assumptions and limits |
| --- | --- |
| Library preservation | Fresh insertion, retaining a source when registering equality, and retiring an active source with a total, exact preset preserve historical reachability. Induction covers a finite history. Actual storage, availability of the implementation and absence of identifier collisions are separate assumptions. |
| Indexed matching | For nonempty patterns, operation and length filtering preserve exact matches with the current eligibility condition. Lean checks reuse before and after an arbitrary edit, plus the overlap needed by a bounded native scan. This model assumes faithful storage of the postings and a correct scanner. Differential tests compare implementations against full scans. |
| Concrete packages | Lean checks primitive signatures, adjacency, parameter activity, guards, argument domains, composed subdomains and relationship maps. A specialization produces a typed witness for the actual normalized primitive vector including hidden arguments. Equality compares the protected observable projection in its stated context. |
| Serving | A greedy proposal block with arbitrary guesses produces a correct nonempty prefix, handles the first stop and advances the logical state. Completed runs satisfying the step law and state-preserving moves agree with the serial target, including restored prefixes when restoration equals fresh prefill. Chunking assumes an associative decomposition into the same ordered state updates. The separate serial replay theorem uses a whole-prompt initialization and proves that replaying only the committed suffix one token at a time gives the same logical successor. Across any finite interleaving of accepted per-request events the emitted tokens form a prefix of the request's serial output. A cancelled cursor cannot be advanced. This relies on the runtime delivering each event to the correct request and leaving other requests unchanged. Ticket lemmas exclude stale or repeated commits across arbitrary progress and transfer histories. A logical handle conservation proof accounts for accepted, failed, stale and cancelled returns. |
| Constructive gain | For automatic admission the receipt includes `Gains.lean` and the prior snapshot. Candidate points must be legal and distinct from every parameterized or fixed alternative supplied by the trusted scope and operation index. The checker also verifies new component cuts, consolidation of multiple earlier families, batch bounds, and a partition separating the endpoints of a previously unavailable equality under its guard. Actual translation, selection of the previous records and the assessment of whether this gain is useful are part of the trusted policy. |
| Static resource witness | A `prompt_steps` trial compares the number of prefill rows for the supplied number and length of uninterrupted equal-length prompts. Rows can share an accelerator call. This proves no latency, throughput, memory or cost improvement. |
| Native controller | The Rattle policy states conditions on integer and Boolean decisions. Parsing, process lifetime, instrumentation and the device remain outside these conditions. The controller is optional and a disagreement stops the affected work. |

The generated checker uses integer arithmetic, finite symbol encodings, and positive divisors. Author-supplied JSON cannot add Lean imports, tactics, executable callbacks, effects or assumptions. The generator, type checker, policy implementation, choice of protected primitive laws, runtime, provider bindings, proof checker, build tools, system libraries, model code, hardware and device drivers are trusted at their respective boundaries. A proof about a formal function does not verify the Python program or a model binary.

The formal stream theorem is a safety result for completed calls. Progress also needs a fair event loop, bounded positive grants, a responsive provider, and a finite number of transfers. Sampled token equality only describes those executions. A multi-token verification call may change a floating-point greedy decision. The bundled cached adapters use singleton target calls after prefill and retain the original prompt length for replay. A block implementation must establish stable greedy decisions and successor state across cache layouts, batch shapes and evaluation orders. Neither `torch.export` metadata nor a finite differential test proves that property. Stochastic sampling requires a separate observation law and proof.

## Inspect a proposed addition

The policy takes a trusted base and an exact candidate Git object. Run the following with the trusted environment and an object store containing both trees.

```sh
python3 -m verified_serving.gate --repo /path/to/repository \
    --base "$BASE_SHA" --candidate "$MERGE_SHA" --reference-test
```

* A `library-pass` result (exit 0) includes the tree IDs, snapshots, gains for each addition and formal receipt. The base must have been checked previously with the same framework.
* `framework-review` (exit 3) sends the whole change to a maintainer. This includes changes to existing files, unrelated paths, uncertain novelty or unmeasured speed claims.
* Any other failure denies automatic approval. Preserve errors, including exhausted budgets. A timeout or a checker crash supplies no evidence.

With `--reference-test`, the trusted runner also instantiates new bindings, both endpoints of relationships and trial points in the stock pipeline. It uses a short, fixed prompt, separate CPU callables, a wrong predictor, stop conditions and repeated requests. A GPU-only scope receives a composition check and `cpu: null`. The runner never launches the submitted workload or executes contributor code. These samples do not extend the theorem or establish a speedup.

The gate compares the complete Git objects of siblings at each path component. Only additional regular, non-executable and content-addressed JSON files under the contribution directory can pass. The change is limited to 32 files, 64 KiB per file and 256 KiB total. Separate limits bound nesting, expression expansion, the size of each region, search and proof generation. The trial policy sends growth beyond 262,144 entries or 256 MiB of contribution data to framework review. The Git gate counts the actual blob lengths across the resulting contribution directory. Local admission uses the compact canonical sizes. These thresholds leave old snapshots available. The gate does not bound Git history, pack size, clones or pre-verification network traffic. Monitor total history, repetitive submissions and verification time. Compact local snapshots and SQLite discovery are rebuildable alternatives to consulting the full repository on each lookup.

### Deployment conditions

[Automatic library merges](merging.md) use a trusted default-branch workflow. A green PR workflow alone never authorizes a merge. Lean checks `Publication.stale` and `Publication.keep_pin` for the abstract ticket comparison and admission transition. The transport, binding from Git objects to the formal catalogue, authenticity of job outputs, enforcement of branch rules and atomic update remain trusted. A changed ticket leaves the model on its current base.

Acceptance changes discovery. Only a deployment operator selects an installation. No GPU service runs in the PR path.

A new `--install` with `--require-library-proof` runs the checker and stores its source files and receipt by content hash. A restore with that flag requires the same evidence. Every restore of an installation containing evidence checks its recorded scope and source hashes. Supply the installation ID through an independent trusted channel. Ordinary verified restart needs no Lean process. Activation checks the complete release content hash, then reads only the selected constructors and dependencies at the recorded byte ranges. It rechecks package identities, domains and composition. Damage anywhere in the archive invalidates activation. Use full `installation.load` for authoring and `installation.reopen` for execution. Run `python3 -m benchmarks.replay` to compare these paths on a synthetic release. This protects reproducibility of the library proof. Device qualification and deployment authorization remain separate.

## Qualify a real target

1. Pin model and tokenizer revisions, weights, provider code, target, runtime, numerical policy, and external state dependencies. Verify that each adapter actually implements the same observed contract. Include every proposed model and accelerator combination.
2. Compare with the pinned baseline on the intended request distribution. Include short and long prompts, stop conditions, partial and total draft rejection, migration, concurrent requests, cancellation, pressure, timeouts and restarts. Measure tail latency, throughput, available memory and transfer volume on the actual target.
3. For training handoff, run on exclusively owned devices. Confirm physical availability after draining, verify an actual trainer allocation, and verify restored model outputs. Rebuild after a partial failure.
4. Exercise the installed artifact from a clean process, including rejection of missing artifacts and changed providers. Retain the original bytes separately. Preserve the measured evidence before authorizing traffic.

The included HTTP endpoint is a local token-level integration surface. Operate a production service only with authentication, tenant isolation, request budgets, bounded queues, telemetry, failure handling and recovery appropriate to that installation. The example fleet uses one coordinator and in-memory requests. It provides no durable distributed consensus, exactly-once recovery after coordinator loss or automatic failover.
