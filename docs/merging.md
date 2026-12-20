# Operate automatic library admission

Keep the PR up to date with `main`. Mark it ready after running the checks in [Contributing](../CONTRIBUTING.md). If another change lands first, update the branch to start fresh verification. The bot never writes to contributors' branches. Framework changes, edits to old packages and mixed PRs require manual review.

## Trust and operation

1. The read-only `verify` workflow reports on the proposed merge tree. It runs framework tests separately for code changes. Required checks are `report` and `framework`. A skipped framework job is expected for a pure data addition.
2. After successful PR CI, `Library admission` runs from the protected default branch via [workflow_run](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run). A successful run only triggers a fresh decision. No PR artifact, cache, script, label, title or approval supplies the verdict.
3. The read-only proof job resolves the open PR by commit and verifies the synthetic merge parents and tree. It reads Git objects without checking out the candidate. The trusted gate rechecks the complete tree difference, immutable package histories, canonical encoding, budget, constructive gain, Lean evidence and CPU reference exercise. Only a library pass yields a receipt. The job log holds the underlying evidence.
4. A separate job on a clean runner receives the receipt via GitHub job outputs. It checks the repository, workflow, attempt, PR identity, base, head, tree and checker, then re-reads the live rules and refs. It is the only job with write access. It invokes the [squash merge API](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request) with the exact head SHA. GitHub's [strict status checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) enforce currency with the base at merge time. A final parent and tree comparison audits the result. The audit cannot undo a merge.

## Configure the repository

Use the repository identity pinned in the trusted workflow and publisher. Keep the default branch `main`, require a pull request, disallow force pushes and deletion, and require strict `report` and `framework` checks from GitHub Actions with no bypass. Require code owner review for framework files. Keep write access limited to trusted maintainers. A repository administrator, compromised runner, changed protections or compromised trusted framework can invalidate these guarantees.

Install [Graphide](https://graphide.com/docs/) for this repository and use its Linux x64 `graphide` label. Use isolated jobs, no shared writable caches across trust boundaries, and no test skipping or result reuse for proof jobs. Confirm [runner permissions and isolation](https://graphide.com/docs/security/) for `workflow_run`, including the restricted writer. Never put deployment secrets in CI. The only required credential is the per-job GitHub token. No resident serving process or GPU is required.

Run `verify` manually on main after connecting the runner. Test one ready data-only PR. Check the receipt, pre-merge heads, resulting squash commit, tree and preserved IDs before relying on the automation. The workflow refuses ambiguous or stale inputs and does not bypass a blocked merge. Rerun the complete workflow after a transient failure. If a merge request times out, inspect the PR and landed tree first.

To halt publication, disable `Library admission` in Actions and cancel in-flight runs. Check the repository for a merge already in progress. An accepted package affects discovery only. Keep serving pinned to a known installation, and use a reviewed PR for any repair to the catalogue.
