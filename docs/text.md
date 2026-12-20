# Serve through a text client

Use this adapter to connect a local client to a trusted, deterministic causal model with a matching tokenizer. The service implements a subset of the [chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [text completion](https://developers.openai.com/api/reference/resources/completions/methods/create) and [model list](https://developers.openai.com/api/reference/resources/models/methods/list) formats. All generation runs in the local installation.

```sh
python3 -m pip install '.[models,text]'
verified-serving serve --model /path/to/weights --tokenizer /path/to/tokenizer \
  --served-name example --cache reconstruct --port 8080
```

This example assumes an append-only, uniform full-attention cache. See the [model intake options](api.md#model-intake) for other state layouts and the numerical contract of each mode.

For an offline byte demonstration without model dependencies, install `.[server]` and use `verified-serving serve --tokenizer bytes --served-name example`. The byte example represents arbitrary output bytes as UTF-8 with replacement for invalid sequences. Use the token endpoint for exact byte IDs.

```sh
curl -N http://127.0.0.1:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"example","messages":[{"role":"user","content":"Hello"}],"temperature":0,"max_completion_tokens":8,"stream":true}'
```

The listener is loopback-only and supplies no authentication. Keep it behind a trusted gateway. Use a separate installation for each trust group when enabling prompt reuse.

* `GET /v1/models` returns the configured ID. `POST /v1/completions` accepts a single nonempty text prompt. `POST /v1/chat/completions` accepts text content in user, assistant, developer and system messages. The installed chat template may restrict roles further.
* Supply one model ID. Generation is greedy, with `temperature=0`, `top_p=1` and `n=1`. For length use `max_tokens`, or `max_completion_tokens` for chat. The default is up to 16 generated IDs within the remaining context. The maximum input body is 64 KiB.
* `stop` accepts one string or up to four strings of at most 256 code points each. The text streamer withholds potential stop suffixes. The returned text excludes the stop. Usage counts token IDs consumed to detect it. The tokenizer's EOS ID terminates the internal stream.
* With `stream=true`, server-sent events end with `[DONE]`. Use `stream_options.include_usage=true` to request a final usage event with an empty choices array. A post-dispatch failure produces an error event. Unsupported options such as tool calls or non-greedy sampling fail the request.

Use only a reviewed local fast tokenizer and template. The default requires exactly the model's token IDs. Some models have padded output matrices. For a reviewed tokenizer whose IDs form a contiguous prefix of the model's output range, `--allow-padded-vocabulary` permits an unused trailing range. If a generated token falls in that range, the text request fails. This option never masks logits, changes an ID or retries with a different token. It is part of the deployment identity. The chat adapter [formats with the template before encoding](https://huggingface.co/docs/transformers/chat_templating) and avoids adding special tokens twice. Test incremental decoding, Unicode boundaries, stop strings and protocol compatibility with your exact tokenizer. The text surface is outside the token-level formal theorem.

Use `--context N` to set an explicit input-plus-output limit at or below the model's advertised context. Requests exceeding it are refused. Copied state is bounded by the declared transport limit (1 GiB per uncompressed transfer). For a large full-attention state, use a smaller explicitly selected context or `--cache reconstruct` if faithful replay is supported.

## Compare against the local target

Run this from the checkout with the models and text extras installed. Both model paths are trusted local directories. The target and drafter must use compatible token IDs.

```sh
python3 -m benchmarks.qualify --model /path/to/target --draft-model /path/to/drafter \
  --device cuda --cache copy --context 2048 --limit 24
```

The benchmark compares token IDs with greedy Transformers generation and checks incremental text decoding. It prints input and output hashes, counts and single-run timings. Use `--prompts FILE` for a local JSON list of user messages. The optional `--controller PATH` and `--allow-padded-vocabulary` arguments have the same meaning as in the server. A mismatch exits unsuccessfully. Test representative inputs, devices and lengths, including stops and batching, before qualifying a configuration. The experiment supplies no guarantee for unseen prompts. Keep hashes local when evaluating private inputs.

A text deployment pin includes the codec identity, protocol and served name. Repeat those options at restore. Startup reports the installation ID on standard error. Token-only and text deployments have different bindings.
