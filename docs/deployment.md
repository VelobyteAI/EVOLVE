# Deploy and operate EVOLVE

## Bind one configuration

Use `evolve serve --config evolve.toml --check-config` on the deployment host. It opens the selected callable and workers, checks available guarantees, and prints the initial plan and each legal configured alternative. It does not start the HTTP listener. A real launch requires the native server wheel or a separately approved controller executable and digest.

Paths for workers, installed programs, installation storage and sockets resolve from the configuration file. Prefix local model and tokenizer directories with `./` or `../` for relative resolution. A Hub model requires an immutable commit in `revision`. Downloads require `allow_download = true`. Supply the tokenizer locally. EVOLVE loads safetensors and disables remote repository code.

* In `[program]` choose one `model` or a trusted installed `provider`. `parameters` holds that program’s own controls. `evolve controls MODEL` describes them. `evolve contract --model PATH --device cuda:0 --context 8192 --parameters '{"cache":"packed","attention":"sdpa"}'` inspects a real binding.
* In `[engine]` choose the worker arrangement, concurrent request bound and optional native artifacts. `private_prefix = true` is restricted to one isolation domain. Pair `prefix.placement` with `prefill.reuse` to select reuse. Never share that cache across customers.
* Each `[[rewrite]]` gives `entry` as a family name or full content ID, a starting `parameters` object and optional `tune` values. An `alternatives` array adds other compatible constructions with their own `entry`, `parameters` and `tune`. A construction can cover several steps.
* Under `[search]` set `max_plans` to bound the cross product. A grid containing an illegal combination fails binding. `lock = ["1.mode"]` preserves that primitive argument across all selected alternatives. Positions start at zero. Set `trials`, `prompt`, `limit`, `concurrency` and `token_budget` for local measurement. Treat those inputs as private.
* To pin a library, add `snapshot = "sha256:…"` at the top and select either `store = "./library.sqlite"` or `snapshot = "./release.jsonl"` inside `[library]`. With neither, the installed library supplies the default. [Update an indexed store](community.md#receive-library-updates).

To compare settings of the callable itself, add, for example, `tune = { capacity = [4, 8] }` to `[program]` and `program_budget = 2` to `[search]` for a program whose initial capacity is eight. Each program uses its own resident load and the complete serving plan grid. Different service identities and different output digests stop the comparison. Pass the resulting `--save-plan` file to `serve --plan` with the same configuration to bind the winning program at startup. A program change requires a fresh deployment. Live switching is limited to serving choices over that resident program.

Set `install = "./installation"` under `[engine]` to retain a fixed deployment. Enable `require_library_proof = true` to recompute and retain its library evidence. Keep the returned installation ID. Inspect it with `evolve inspect-installation DIRECTORY ID`. Restore using `--install DIRECTORY --restore ID` with the original callable, frontend, capacity, isolation and controller settings. A missing dependency or different binding stops restoration. Use `benchmark --restore ID --install DIRECTORY --refine` with those same bindings to explore a newer catalogue while preserving the original locks.

## Choose a model implementation

Use `evolve providers` to discover local model specifications, kernels and compatible auxiliary programs. A checkpoint directory selects the Transformers loader. To use a registered original implementation, select its name in `[program]` and set `checkpoint` to the local safetensors directory. For example, inspect `evolve controls qwen3_1_7b --checkpoint ./models/Qwen3-1.7B --device cuda:0 --context 8192` before selecting its parameters.

The [paged example](../examples/paged.toml) uses a compatible installed kernel package and the same tokenizer. Inspect the `page_backend` choices from `evolve controls ./models/Qwen3-1.7B --device cuda:0 --context 8192`. Choose `vllm` or `sglang` in `parameters` with the matching library installed. A cross-provider benchmark requires compatible builds of both packages. Verify output agreement on your workload before selecting a result. Device-specific controls belong to their providers.

[Capture local timing and optional hardware counters](profiling.md) separately from performance trials. Explicit extraction can change the workload timing.

## Place workers

For a group of identical local callables, `replicas` makes one instance per replica on the selected device. To choose individual devices or hosts, omit `[program]` and set `workers = "./workers.json"` under `[engine]`. Use one file containing a JSON array. Each element is a local worker argument list, a connection or another group. A group may specify its own list of `choices` with the same `entry`, `parameters`, `tune` and `alternatives` as the outer plan. Set `lock` beside `choices` for constraints inside that group. Each level uses the guarantees of its own members.

```json
[
  {
    "members": [
      ["--model", "/models/Qwen3-1.7B", "--device", "cuda:0", "--context", "8192", "--cache", "packed"],
      ["--model", "/models/Qwen3-1.7B", "--device", "cuda:1", "--context", "8192", "--cache", "packed"]
    ],
    "choices": [
      {"entry": "placement", "parameters": {"selection": "least_loaded"}},
      {"entry": "prefill.blocks"},
      {"entry": "local", "alternatives": [{"entry": "migrate"}]},
      {"entry": "generation"}
    ]
  },
  {
    "connect": "worker-3.internal",
    "port": 9443,
    "ca": "trust/ca.pem",
    "cert": "trust/coordinator.pem",
    "key": "trust/coordinator.key"
  }
]
```

This example permits two implementations of the inner handoff. With the nine root combinations in the sample deployment, set `max_plans = 18` or higher. The initial binding counts toward the limit even when it is omitted from a tuning list. `benchmark --save-plan` records the entire selected tree. With the control socket enabled, activation changes the root and all inner bindings in one operation for new requests. Earlier requests retain their own selections at each level.

Launch a remote member on a private network with a dedicated certificate authority. Use separate client and server certificates. A worker accepts one active coordinator. Certificate paths in the worker file resolve beside that file. Local worker argument lists use the process working directory.

```sh
evolve worker --listen 0.0.0.0 --port 9443 \
  --ca /run/trust/ca.pem --cert /run/trust/worker.pem --key /run/trust/worker.key \
  --model /models/Qwen3-1.7B --device cuda:0 --context 8192 --cache packed
```

The coordinator verifies the certificate hostname. Set `server_name` if the connection address differs from the certificate name. Use `peer` on the connection or `--peer` on the worker to additionally pin the other party's DER certificate digest. Keep keys outside the repository. The connection binds the authenticated peer to the execution identity. Rotate certificates with a fresh installation.

Every member must implement the same service identity. `migrate` also needs portable state with the same wire identity. A transfer validates the request, state generation, offset, encoding, size and payload. Requests on a lost worker fail explicitly. Reconnect by replacing the failed deployment. No in-flight stream is silently replayed.

## Choose memory and execution

The supplied callable owns its representation. For full-attention Transformers models, `packed` batches heterogeneous lengths and keeps contiguous per-request tensors. The graph option captures eligible single-token calls on CUDA, retains up to `graph_entries` graphs and uses the packed path above `graph_tokens`. Different shapes can affect greedy token choices. Measure quality and capacity for the selected binding.

[The paged example](../examples/paged.toml) uses vLLM kernel calls behind the Transformers callable. Install `vllm==0.34.0` and `transformers==5.22.2` on CUDA. The adapter handles compatible full-attention Qwen3 and Llama layouts with 16-bit weights and supported head sizes. It allocates `page_count` pages of `page_tokens` tokens. Completed pages may be shared. A partially filled page is copied before extension. Set `graph_entries` to zero for eager execution. Reserve space for concurrent states and their successors. Dynamic routing and migration conservatively reserve headroom on every possible owner.

To extend state onto a local filesystem, set `memory_directory` in `[program]` to a private mode-0700 directory on the target volume. Put `resident_states` and `spill_mib` inside `parameters`. The adapter evicts idle states beyond the resident count, verifies each read and releases anonymous files with their final owner. Use a protected encrypted volume. This storage lasts only for live requests.

## Change plans under load

Set `control_socket = "/run/evolve/control.sock"` under `[search]`. Use a directory owned by the server account with permissions 0700. Leave `install` unset. The operator socket is local, disabled by default and separate from inference.

```sh
evolve control --socket /run/evolve/control.sock status
evolve control --socket /run/evolve/control.sock plans --offset 0 --limit 16
evolve control --socket /run/evolve/control.sock stats
evolve control --socket /run/evolve/control.sock activate "$PLAN" --expected "$REVISION"
```

An external optimizer can read counters, run its own search and choose any listed plan. Use the current revision for each change. An old revision, unknown plan, unsupported transfer or change to prefix storage is refused. To roll back, activate the original plan with the latest revision. Accepted requests retain their selection through final release. Changing a model, environment, storage layout or worker tree requires a separately bound deployment. Drain the original before retiring it.

## Yield CUDA memory for training

On exclusively owned local CUDA providers enable `training_handoff = true` under `[engine]` with the control socket. Pause new traffic at ingress first.

```sh
evolve control --socket /run/evolve/control.sock sleep --minimum-bytes "$BYTES" --expected "$REVISION"
evolve control --socket /run/evolve/control.sock status
evolve control --socket /run/evolve/control.sock wake --expected "$SLEEP_REVISION"
```

Start the trainer only after sleep completes and every target reports sufficient released bytes. Relinquish training memory before wake. Resume traffic after readiness and the model identity have been checked. Offload preserves weights. The [provider API](api.md#training-handoff) also handles replacing weights. Failed restoration keeps serving closed.
