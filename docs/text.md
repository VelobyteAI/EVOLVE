# Connect an inference client

Start the service using the [deployment guide](deployment.md). Set `EVOLVE_BASE_URL` to the external address ending in `/v1`. A non-loopback listener requires `token_env` containing the name of an environment variable. Set that variable to a random ASCII bearer token of at least 32 non-space printable characters. The listener expects TLS termination and traffic controls at the ingress. Never put the token in a config file or Git.

```sh
curl --fail --silent --show-error "$EVOLVE_BASE_URL/models" \
  -H "Authorization: Bearer $EVOLVE_API_KEY"
curl --fail -N "$EVOLVE_BASE_URL/chat/completions" \
  -H "Authorization: Bearer $EVOLVE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen3-1.7B","messages":[{"role":"user","content":"Summarize continuous batching."}],"temperature":0,"max_completion_tokens":512,"stream":true,"stream_options":{"include_usage":true}}'
```

The server supports the following subset of the [chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) and [text completion](https://developers.openai.com/api/reference/resources/completions/methods/create) interfaces.

| Path | Request and response |
| --- | --- |
| `GET /ready` | Readiness, bound model and current plan. Draining, sleeping and failed fleets are unavailable. |
| `GET /v1/models` | The configured text model ID. |
| `POST /v1/chat/completions` | One list of text messages with user, assistant, developer or system roles, subject to the installed chat template. |
| `POST /v1/completions` | One nonempty text prompt or one array of token IDs from the selected tokenizer. |
| `POST /v1/generate` | Integer `tokens` and `max_tokens`, with optional stop IDs and streaming. |

Specify the configured model ID. Use greedy decoding with `temperature=0`, `top_p=1` and `n=1`. Chat accepts `max_completion_tokens` or `max_tokens`. The default is 512 output tokens or the remaining context, whichever is smaller. A deployment can change `default_max_tokens`. The maximum request body is 64 KiB. Extra fields, sampling distributions and tool calling are refused.

`stop` accepts one string or up to four strings of at most 256 code points each. Output excludes the detected stop. Usage counts token IDs consumed to detect it. With `stream=true`, server-sent events end with `[DONE]`. Use `stream_options.include_usage=true` for a final usage event with an empty choices array. Disconnecting cancels the request. Do not concatenate a retried response onto an interrupted stream.

Expect HTTP 400 on invalid input, 401 for missing or wrong authentication on protected listeners, 429 for exhausted request or state capacity and 503 while unavailable. A failure after streaming starts is communicated in the stream.

Use a reviewed local fast tokenizer and its matching template. The tokenizer’s EOS ID ends generation by default. Use the optional Boolean `ignore_eos` to request a fixed generation budget. Both text routes also accept `stop_token_ids`, which remain active when the default EOS is disabled. The boundary includes the last ID in its count. Text decoding omits special tokens. `allow_padded_vocabulary` permits an unused suffix of the model vocabulary. An emitted unmapped ID fails the request. Test incremental decoding, Unicode boundaries, the [chat template](https://huggingface.co/docs/transformers/chat_templating) and stops on your exact model. The local byte example uses replacement characters for invalid UTF-8. Use the token endpoint when exact IDs are needed.
