# EVOLVE

EVOLVE serves model requests through a single endpoint. Choose a callable, run it on one worker or a fleet, and select the implementation of each serving step from the same searchable library. Every running request keeps the plan it started with.

## Serve a model

Use the Linux x86-64 server wheel built from the reviewed revision. Install the model and HTTP dependencies in your serving environment.

```sh
python3 -m pip install ./dist/evolve-0.1.0-py3-none-linux_x86_64.whl 'torch>=2.6' 'transformers==5.22.2' 'uvicorn>=0.30,<1'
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

The [HTTP guide](docs/text.md) covers greedy text and chat completions, token streams, capacity errors and supported fields. For local use with no account, key, weights or hosted service, run `evolve serve --config examples/offline.toml` with the server wheel and Uvicorn. The offline example uses a deterministic byte callable to exercise the protocol. For library exploration alone, `python3 -m pip install .` provides the portable CLI.

## Select a deployment

```sh
evolve list
evolve inspect prefill.fixed
evolve refine prefill.fixed --lock 0.tokens
evolve benchmark --config evolve.toml --save-plan selected.json
evolve serve --config evolve.toml --plan selected.json
```

`serve` selects the first configured binding unless you supply a measured plan. `benchmark` only compares points you allow in the file. It records the model, worker, controller and library identities needed to reject a mismatched selection. Keep the result private. A running server does not start a search agent.

[Configure workers, release memory to training, or switch plans under load](docs/deployment.md). [Use your own search or Egglog](docs/api.md#discover-and-search) over the same guarded alternatives. [Inspect vLLM measurements and control sharing](docs/community.md).

## One project, two contribution paths

| Location | How changes land |
| --- | --- |
| [`framework/`](framework) | The serving runtime, providers, semantics, verifiers and tests require owner review. CI and repository policy are also protected. |
| [`library/`](library) | Submit immutable declarations with a checkable gain. Eligible additions can be verified and squash-merged automatically by the [admission workflow](docs/merging.md). |

[Contribute a rewrite](CONTRIBUTING.md), [check a proof](docs/verification.md) or [bind a new callable](docs/api.md#supply-a-callable). Historical IDs remain valid when a general implementation absorbs a specialization. A library update expands the search space. It leaves the selected deployment alone.

## License and data

The [EVOLVE Community License](LICENSE.md) grants eligible users free local use. Organizations above US$10 million in annual revenue require a commercial license from Velobyte, Inc. [Contact sales](https://velobyte.ai/contact) for commercial or private terms.

Sharing is disabled by default. You can explicitly enable contribution submission, private aggregate measurements, or both. Shared optimizations can become public. Measurements and aggregate performance knowledge remain private. See the [Community Sharing Terms](framework/evolve/TERMS.md).
