# Control sharing and receive library updates

A fresh profile sends no contributions or measurements. Search, serving, benchmarking and direct GitHub PRs work without an EVOLVE account or enrollment. Installing a model or fetching a library release can still contact the source you choose.

## Choose a profile

EVOLVE stores its local profile under `~/.evolve`. Set `EVOLVE_HOME` to a private directory owned by the process user for a separate profile. Keep agent, test and production profiles separate. Never commit their contents.

```sh
evolve community status
```

An unused profile reports `enabled` as false and `pending` as zero. The [sharing notice](../framework/evolve/SHARING.md) explains the data, recipients, retention and deletion process. Review the exact scope and destination before enabling uploads. Set `NOTICE_DIGEST` to the full `sha256:` value printed by the notice command for that scope.

## Submit contributions automatically

[Ordinary PRs](../CONTRIBUTING.md) are always available. For automatic submission, sign in to GitHub CLI as the intended contributor and check the account. The account needs branch write access to `VelobyteAI/EVOLVE` or an existing fork at `<login>/EVOLVE`.

```sh
gh auth status --hostname github.com
evolve community notice --share contributions
```

After reviewing the notice and declarations, enable this profile and verify its GitHub account and repository.

```sh
evolve community enable --share contributions --accept "$NOTICE_DIGEST"
evolve community status
```

The following command can **push a branch and open a PR** under that account. Run it against a clean base and a directory of newly packaged declarations.

```sh
evolve --packages library contribute proposal/*.json
evolve community sync
evolve community status
```

The CLI checks admission, proofs and reference execution before submitting eligible records. A successful local `publish` also queues eligible additions while this scope is enabled. `package` and `check` stay local. GitHub receives the declarations, including their synthetic trial inputs and proof terms. The PR follows [normal verification](merging.md). Check the PR number and state in `contributions`. An acknowledged submission can still be pending review or refused.

## Share private measurements

This scope requires an operator-provided HTTPS service root including the version path. Set `EVOLVE_ENDPOINT` to this root. EVOLVE appends `/measurements`. For the Velobyte receiver, provision the publishable client key as `EVOLVE_INTAKE_PUBLIC_KEY` in the environment of every reporting process. Keep database credentials and privileged keys out of clients.

```sh
evolve community notice --share measurements --endpoint "$EVOLVE_ENDPOINT"
```

After reviewing the notice and setting `NOTICE_DIGEST`, enable this scope before launching the server.

```sh
evolve community enable --share measurements --endpoint "$EVOLVE_ENDPOINT" \
  --accept "$NOTICE_DIGEST"
evolve community status
```

This scope sends no declarations to GitHub. Choose `--share all` for both flows, using the measurement endpoint and a configured GitHub account.

| Source | Eligible private data |
| --- | --- |
| `benchmark` | One report per sampled alternative, including the selection, timing summaries, workload sizes and work counters. |
| `serve` | Per-plan aggregate activity over 60-second intervals and a final interval at orderly shutdown. A live switch attributes in-flight requests to their admitted plan. |
| `diagnostics` | Supported vLLM counters, histogram buckets and rates with labels removed. |

Reports can include software version, hardware class, configuration fingerprints, construction IDs and positions of bound parameters in their domains. These can identify a deployment. The client excludes prompt and output content, token sequences, metric labels, environment variables, paths, model weights and credentials. Raw traces, profiler databases and custom probes stay local. Protect them as deployment data. Public library queries expose no private performance results.

## Read vLLM metrics

```sh
evolve diagnostics --url "$VLLM_METRICS_URL"
evolve diagnostics --file latest.prom --previous earlier.prom --interval 60
evolve diagnostics --file latest.prom --metric my_counter_total
```

Read a Prometheus snapshot up to 8 MiB over HTTPS, from a loopback development endpoint, a file or standard input (`--file -`). Use the actual elapsed seconds between snapshots. The CLI omits rates when a cumulative counter decreases or the sample count changes. A named extra metric stays local. Enabling measurements also applies to supported metrics read from files.

## Retry or disable sharing

```sh
evolve community sync
evolve community status
evolve community disable
```

The bounded local queue retains pending deliveries during an outage. `sync` retries a bounded batch and refreshes submitted PR states. Check `pending` and the recent receipt IDs in `measurements` and `contributions`. Local success alone does not confirm receipt. Check the selected account, access and destination if entries remain pending.

Disabling clears local consent, pending uploads and receipt history. Save any needed receipt IDs first. It cannot recall a delivered report or published contribution. Disable the old enrollment before changing scope, destination or account. Enabling again requires the current notice digest and applies only to new work.

## Receive library updates

```sh
evolve --packages library export release.jsonl
evolve --store catalogue.sqlite sync release.jsonl --revision "$RELEASE_ID"
evolve --store catalogue.sqlite match prefill --fact assigned
evolve --store catalogue.sqlite inspect prefill.fixed
```

Set `RELEASE_ID` to the trusted destination snapshot ID obtained independently of the transfer. `evolve sync` imports library records. `evolve community sync` handles uploads. A complete export must contain every prior local object. An incremental file must start at the current local head. Use `evolve --store catalogue.sqlite export changes.jsonl --since "$OLD_ID"` to create one and `evolve --store replica.sqlite sync changes.jsonl --base "$OLD_ID" --revision "$NEW_ID"` to consume it. The sync command also accepts an explicit HTTPS URL. Updates validate data identities, constraints, dependencies and the destination revision before publishing the local index atomically. Use only approved releases. Sync does not compile code or confer proof authority.

Fresh queries see the new revision and all its parameter domains immediately after publication. A process holding an existing snapshot keeps its earlier view. Use `reader = store.reader()` and `search = reader.refresh()` in a long-lived optimizer. Refresh applies additions to the pinned library and updates affected postings. A running installation changes only at an operator-authorized switch or restart.
