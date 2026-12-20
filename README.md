# EVOLVE

EVOLVE is an experimental LLM serving engine with a searchable library of checked implementations.

**Do not use EVOLVE in production yet.** Read [the serving contract](SPEC.md) and [Rattle’s threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) before evaluating a deployment.

Run stateful programs on local or remote workers. Serve a model through an OpenAI-compatible endpoint, compare configurations against the same traffic, and switch plans without interrupting active requests. A request keeps the plan it started with.

[Launch a deployment](docs/deployment.md) · [Search the library](docs/api.md) · [Measure a run](docs/profiling.md) · [Contribute](CONTRIBUTING.md)

## Serve a model

Use the Linux x86-64 server wheel built from the reviewed revision. Install the model and HTTP dependencies in your serving environment.

```sh
python3 -m pip install ./dist/evolve-0.1.0-cp311-abi3-linux_x86_64.whl 'torch>=2.6' 'transformers==5.22.2' 'uvicorn>=0.30,<1'
evolve serve --config evolve.toml --check-config
evolve serve --config evolve.toml
```

[The deployment file](evolve.toml) expects an installed Qwen3-1.7B checkpoint and its tokenizer under `models/Qwen3-1.7B` on a CUDA host. Set `EVOLVE_API_KEY` through your secret manager and terminate TLS at the ingress. Set the model path and capacity to fit your hardware. [Build the wheel](docs/verification.md#build-a-server-wheel) from source if needed.

Use the OpenAI client with your gateway address in `EVOLVE_BASE_URL`, including `/v1`.

```python
import os
from openai import OpenAI

client = OpenAI(base_url=os.environ["EVOLVE_BASE_URL"], api_key=os.environ["EVOLVE_API_KEY"])
stream = client.chat.completions.create(
    model="Qwen3-1.7B",
    messages=[{"role": "user", "content": "Explain continuous batching in three sentences."}],
    temperature=0,
    max_completion_tokens=512,
    stream=True,
)
for chunk in stream:
    if chunk.choices:
        print(chunk.choices[0].delta.content or "", end="", flush=True)
```

The [HTTP guide](docs/text.md) covers greedy text and chat completions, token streams, capacity errors and supported fields. For local use with no account, key, weights or hosted service, run `evolve serve --config examples/offline.toml` with the server wheel and Uvicorn. The offline example uses a deterministic byte callable to exercise the protocol. For local library exploration, install the CLI with `python3 -m pip install .` on a host with a C11 compiler and Python development headers.

## Select a deployment

```sh
evolve providers
evolve profilers
evolve list
evolve inspect prefill.fixed
evolve refine prefill.fixed --lock 0.tokens
evolve benchmark --config evolve.toml --save-plan selected.json
evolve serve --config evolve.toml --plan selected.json
```

`serve` selects the first configured binding unless you supply a measured plan. `benchmark` only compares points you allow in the file. It records the model, worker, controller and library identities needed to reject a mismatched selection. Keep the result private. A running server does not start a search agent.

[Configure recursive worker groups, release memory to training, or switch plans under load](docs/deployment.md). [Use your own search or Egglog](docs/api.md#discover-and-search) over the same guarded alternatives. [Inspect vLLM measurements and control sharing](docs/community.md).

## One project, two contribution paths

| Location | How changes land |
| --- | --- |
| [`framework/`](framework) | Changes to the runtime, providers, semantics, verifiers and tests require [owner review](docs/architecture.md). CI and repository policy are also protected. |
| [`library/`](library) | Submit immutable declarations with a checkable gain. Eligible additions can be verified and squash-merged automatically by the [admission workflow](docs/merging.md). |

[Contribute a rewrite](CONTRIBUTING.md), [check a proof](docs/verification.md) or [bind a new callable](docs/api.md#supply-a-callable). Historical IDs remain valid when a general implementation absorbs a specialization. A library update expands the search space. It leaves the selected deployment alone.

### What the checks cover

```text
Library PR   → protected parser → isolated proofs and reference calls
                                            ↓
                                   reviewed publisher → searchable library
                                                              ↓
Operator configuration + supplied callable → selected plan → serving workers
```

The [specification](SPEC.md) explains which outputs, state transitions and effects the proofs cover. OpenAI clients can use the documented greedy completion, chat and streaming subset. Verify the [supported fields](docs/text.md) before switching traffic from vLLM or SGLang.

## License and data

EVOLVE is free to use commercially under the [Apache License 2.0](LICENSE.md). Opening a pull request requires no extra sign-off.

Sharing is disabled by default. You can explicitly enable contribution submission, private aggregate measurements, or both. Shared optimizations can become public. Measurements and aggregate performance knowledge remain private. See the [sharing notice](framework/evolve/SHARING.md).
