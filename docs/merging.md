# Operate automatic library admission

The default branch is `main`. Keep a proposal current and mark it ready after following [Contributing](../CONTRIBUTING.md). Submit additions only. A protected change, edited historical package, mixed diff or dependency outside the checked budget cannot enter the automatic lane.

## Trigger a check

Open, update, reopen or mark the PR ready to run verification. GitHub Actions dispatches the required jobs to Graphide. New pushes cancel obsolete verification runs for the same PR. Edits to the description or title do not trigger builds. If an acknowledgement was missing, correct the body and reopen the PR or mark it ready. Publication reads the current terms again.

## Decision sequence

1. The read-only `verify` job loads the protected base and reads the proposed merge tree as Git objects. The cheap checks cover path, mode, extent, canonical bytes, identity, syntax, terms, constraints, reachability and gain. A rejected library proposal stops before proof setup. A framework change goes through `make lint` and its own isolated tests.
2. A library candidate that passes preflight uses the pinned toolchain for the generated Rattle obligations, native AnTT verdicts, Lean checks and the reference execution. `report` and `framework` are the required checks. Framework tests are skipped for a pure library addition.
3. A protected [workflow run](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run) resolves the unique open PR for the successful revision. A fresh read-only job rechecks the PR, base, synthetic merge parents and exact tree, replays admission from trusted code and emits a receipt only on success. Candidate scripts, caches, labels and PR artifacts never supply the receipt.
4. The isolated `publish` job alone receives `contents: write`. It rechecks the repository, PR, source run, workflow attempt, base, head, tree, checker, terms and live rules. The [merge API](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request) receives the exact head SHA and squash method. GitHub enforces strict currency with the base. The job then checks the resulting parent and tree. A post-merge mismatch requires an immediate publication stop and investigation.

## Repository and runner

Keep the pinned repository identity, strict `report` and `framework` checks from GitHub Actions, protected owner review, stale approval dismissal, required conversation resolution and squash-only merges. Disable bypasses, force pushes and deletion. Keep the sole library exception confined to canonical packages. The [base branch owns the review rules](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners). A framework PR needs an eligible owner other than its author.

Use the `graphide` Linux x64 label with independent ephemeral jobs. Confirm [runner isolation](https://graphide.com/docs/security/) and turn off check skipping and shared writable caches across the trust boundary. No GPU or resident server is required. By default a dedicated read-only step retrieves the [pinned compiler](verification.md#build-a-server-wheel) after preflight. The next step validates both digests and builds the EVOLVE proof tools from source. An approved read-only proof kit may instead be selected using both repository variables `EVOLVE_KIT_DIR` and `EVOLVE_KIT_ID`. Do not provide deployment, telemetry or personal credentials.

Verify a real contribution before relying on automatic merges. Compare the preflight and proof IDs, checks, squashed tree and prior lookups. If the base changes, update the submitting branch and reverify. After a timeout inspect the landed tree before retrying. Set `EVOLVE_ADMISSION_PAUSED=true` in repository variables, disable the admission workflow and cancel pending jobs to halt publication. Confirm whether a merge was already in progress. A merged declaration changes only the available search space.
