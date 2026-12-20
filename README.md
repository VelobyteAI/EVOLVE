# EVOLVE

Run a model behind one stateful step interface. Select how to place requests, split prompts, move state between instances and grant decode work. Inspect the exact implementation you chose or search its declared alternatives.

**Private development release.** See [how verified library PRs merge](docs/merging.md). The default example runs offline with Python 3.11 or newer. It requires no weights, database service, compiler or GPU.

```sh
python3 -m verified_serving demo
python3 -m verified_serving demo --replicas 2 --migrate --drafter suffix
```

Both commands generate eight integer tokens from the same prompt. The second moves the request across two in-process instances. Try `--prompt '[4,5,6]' --limit 12`. The reference model uses byte IDs. It demonstrates execution and does not generate human language.

## Choose an installation

In your own Python environment, run `python -m pip install .`. This provides the `verified-serving` command. All examples also work from the checkout with `python3 -m verified_serving` in its place.

| Task | Install |
| --- | --- |
| Token demo, package inspection, reference search | Python only |
| HTTP server on loopback | `python -m pip install '.[server]'` |
| Torch and Hugging Face adapters | `python -m pip install '.[models]'` |
| Bounded Egglog plan extraction | `python -m pip install '.[search]'` |
| Check proof obligations | Install Lean 4.19.0 on PATH |
| Run the native index | Rust 2021-compatible rustc and Make on Linux |

The [Rattle control policy](native/rattle/README.md) is optional and research-only. Never send third-party programs to the Rattle toolchain. The default local example needs no build.

### Run the model examples

```sh
verified-serving demo --model tiny-scan --capture
verified-serving contract --model tiny-state --capture --drafter ngram
verified-serving contract --model tiny-llama --drafter ngram --parameters '{"order":3}' --formal
verified-serving demo --model tiny-llama --device cuda --cache copy \
  --draft-model tiny-llama --draft-device cpu --replicas 2 --migrate
```

The examples initialize tiny deterministic models locally. `tiny-scan` recomputes a prefix, `tiny-state` updates a hidden vector and a position counter, and `tiny-llama` uses attention. Use `--device cpu` if needed. A GPU model and a CPU drafter are bound together **inside the callable**. No draft protocol crosses the serving boundary. On compatible Transformers models use `--cache reconstruct` to retain the full-attention cache locally. Use `--cache copy` to transfer the tensors. The default prefix mode keeps only committed token metadata and rebuilds the model state on demand. The [model intake guide](docs/api.md#model-intake) explains replay and the separate uncached contract. See [real model checks](docs/text.md#compare-against-the-local-target) for an offline comparison against direct target generation.

### Explore the library

```sh
verified-serving inspect prefill.fixed
verified-serving refine prefill.fixed --lock 0.tokens
verified-serving equivalents prefill.fixed --fact assigned --historical
verified-serving match --start 2 --fact committed --pending
verified-serving search --fact fleet --fact portable
verified-serving controls tiny-llama
verified-serving benchmark --trials 5 --lock 1.tokens --save-plan best.json
verified-serving demo --plan best.json
verified-serving benchmark --vary '{"drafter":["none","suffix"],"width":[0,4]}' --max-plans 4
```

The old 512-token implementation resolves to eight 64-token blocks in direct mode. The current default is different. The lock preserves the token count while exposing alternative implementations. Pending matches explain which guarantees the previous operation or target must supply.

A saved benchmark plan is tied to the measured runtime, providers, weights, target settings, private reuse permission and controller. Replay with those same options. The report records per-trial timings, prompt rows, calls and transfer bytes. To evaluate a particular contribution against its declared baseline, see [the local trial example](CONTRIBUTING.md#try-a-local-contribution).

### Run a server

```sh
verified-serving serve --port 8080
curl -s http://127.0.0.1:8080/v1/generate -H 'Content-Type: application/json' \
  -d '{"tokens":[1,2,3],"max_tokens":8,"stream":true}'
```

This is a loopback token API with optional server-sent events. Operate behind your own authenticated gateway. It has no administrative or training endpoints.

To try a text client, run `verified-serving serve --tokenizer bytes --served-name example` instead. Set the client's base URL to `http://127.0.0.1:8080/v1`, choose model `example` and temperature zero. See [local text serving](docs/text.md) for the supported subset and a real tokenizer.

To opt into same-prompt reuse for a dedicated single group, add `--private-prefix`. Never enable this across isolated tenants. A provider must explicitly permit reuse. A plan can still choose to process the entire prompt.

### Reproduce a selection

```sh
verified-serving demo --install .verified-serving
# Use the returned installation ID, including sha256:.
verified-serving inspect-installation .verified-serving "$INSTALLATION"
verified-serving demo --install .verified-serving --restore "$INSTALLATION"
```

Inspection checks the local record and release without loading model code. Use `--full` to see the provider metadata. Add `--require-library-proof` on both demo commands to check the full library at installation and require the stored proof artifacts on restart. Use `verified-serving benchmark --install .verified-serving --restore "$INSTALLATION" --refine` to try current alternatives while retaining locks.

A pin binds the snapshot, exact plan, implementation identity, provider, target, weight identity, request limit, prefix permission and any selected frontend or controller. Repeat those launch options on restore. Keep the original runtime and model files. Missing bytes or a different runtime fail closed. A new library publication never changes an installed plan.

## Extend and verify

* [Contribute a construction](CONTRIBUTING.md) explains the package grammar, proof boundary and review paths.
* [Use the Python API](docs/api.md) covers search, provider contracts, remote workers and accelerator handoff.
* [Verification and deployment](docs/verification.md) distinguishes checked propositions from assumptions, testing and remaining release work.

Run `make test` for the available Python checks. Run `make verify` with Lean and rustc installed to require the formal checks, Rust tests and cross-implementation matching tests. Optional provider and Egglog tests report skips when dependencies are absent. Run `make benchmark` and `make benchmark-store` for synthetic scaling comparisons. `python3 -m benchmarks.migration` exercises raw and compressed CPU/CUDA transfers with the models extra. Install `.[integration]` for the local client and loopback checks.

This workspace is pre-publication. The approved commercial threshold is annual revenue over US$10 million. See [distribution terms](docs/distribution.md) before external use.
