# Share contributions and keep measurements private

An installation starts offline. Serving, search, verification, benchmarking and replay work locally with installed dependencies. Neither an EVOLVE account nor a connection to Velobyte is required. A local deployment never enrolls a machine for customer traffic.

## Submit a proposal

The [contribution guide](../CONTRIBUTING.md) covers direct PRs. To use a configured HTTPS receiver instead, review the [sharing terms](../framework/evolve/TERMS.md), the proposed files, and the scopes you need.

```sh
evolve community terms --endpoint "$EVOLVE_ENDPOINT" --share contributions
evolve community enable --endpoint "$EVOLVE_ENDPOINT" --share contributions --accept "$TERMS_DIGEST"
evolve contribute proposal/*.json
evolve community sync
evolve community status
```

Use the exact digest returned by `terms`. The endpoint is the service root including its version path. An acknowledgement records receipt. The publisher still applies preflight, opens an ordinary PR for an eligible batch, and waits for independent CI. Check the receipt status and PR number. An existing contribution, an obsolete base and a rejected package have separate handling. Local `publish` also queues eligible new records after successful verification when contributions are enabled. Packaging alone leaves the files local.

Choose `measurements` for private measurements alone or `all` for both flows. The choice applies only to this local profile. The default profile is under `~/.evolve`. Set `EVOLVE_HOME` to a separate private directory before running the CLI for an independent profile. Run `evolve community disable` to clear local consent, outstanding submissions and receipt history. Changing destination, scope or terms requires new acceptance. Disabling cannot recall an already published contribution.

## Inspect performance

```sh
evolve diagnostics --url "$VLLM_METRICS_URL"
evolve diagnostics --file latest.prom --previous earlier.prom --interval 60
evolve diagnostics --file latest.prom --metric my_counter_total
```

Read a bounded Prometheus snapshot over HTTPS, from a loopback development endpoint, or from a file or standard input. A named extra vLLM metric stays local. Compare cumulative snapshots with their actual elapsed seconds. Counter resets do not imply a negative rate. The report includes available request load, cache pressure, token totals and latency buckets. Missing metrics stay absent.

When measurements are enabled, eligible benchmarks and diagnostic reads can queue aggregate numeric reports. Hardware class, workload sizes, public construction IDs, positions of bound values in their registered domains, timing summaries and configuration fingerprints can identify a deployment. Metric labels, prompt tokens, text, answers, credentials, local paths and weights are excluded. The receiver stores measurements separately from contributions. Public search contains no private measurements or cross-deployment rankings. The upload queue is bounded. Use `evolve community sync` to retry after an outage. The serving loop never waits for the receiver.

## Receive library updates

```sh
evolve export release.jsonl
evolve --store catalogue.sqlite sync release.jsonl --revision "$RELEASE_ID"
evolve --store catalogue.sqlite match prefill --fact assigned
evolve --store catalogue.sqlite inspect prefill.fixed
```

Obtain the trusted destination ID independently of the transfer. A complete export must contain every prior local object. An incremental file must start at the current local head. Use `evolve --store catalogue.sqlite export changes.jsonl --since "$OLD_ID"` to create one and `evolve --store replica.sqlite sync changes.jsonl --base "$OLD_ID" --revision "$NEW_ID"` to consume it. The sync command also accepts an explicit HTTPS URL. Updates validate data identities, constraints, dependencies and the destination revision before publishing the local index atomically. Use only approved releases. Sync does not compile code or confer proof authority.

Fresh queries see the new revision and all its parameter domains immediately after publication. A process holding an existing snapshot keeps its earlier view. Use `reader = store.reader()` and `search = reader.refresh()` in a long-lived optimizer. Refresh applies additions to the pinned library and updates affected postings. A running installation changes only at an operator-authorized switch or restart.
