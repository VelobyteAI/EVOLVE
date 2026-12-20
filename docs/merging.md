# Operate automatic library admission

Submit one current, ready PR against `main` using [Contributing](../CONTRIBUTING.md). EVOLVE is Apache-2.0. Admission ignores the PR title, description and license acknowledgements. Contributors can leave sharing disabled.

## Identify the review path

| Proposed change | Result |
| --- | --- |
| Append eligible `library/<digest>.json` files | Verify their exact contents for automatic publication. |
| Change any protected file, including tests, proof boundaries or workflows | Require framework review, even with library additions. |
| Edit or delete a historical declaration | Refuse automatic admission. Publish a checked relationship to a new declaration instead. |
| Send a malformed or oversized batch, an alias, or a declaration with no supported gain | Refuse before installing the proof toolchain. |

Use at most 32 new files, 64 KiB per file and 256 KiB per batch. The automatic lane stops at 262,144 records or 256 MiB of formatted packages. Every record must justify its own contribution. A decomposition can introduce several levels in one submission. Each new component must provide a new selectable binding and appear inside a strictly larger admitted parent. Structural and adaptive witnesses do not establish a measured latency or throughput improvement.

## Route review

The protected [architecture rules](../framework/tools/architecture/rules/roles.toml) declare a single machine-reviewed role. Every other role defaults to human review. CI classifies both sides of renames and every changed path using the protected base. One unknown or human-owned path puts the entire PR in the human lane. Lint checks that [CODEOWNERS](../.github/CODEOWNERS) projects the same exception. An edit to a previous declaration stays in the machine lane and fails admission. Neither a failed proof nor a stalled publication requests a human override.

For [Devin Review](https://docs.devin.ai/work-with-devin/devin-review#scoped-rules-and-exclusions), disable independent automatic analysis for this repository, including any overlapping personal rules. A repository-wide automatic analysis exclusion can cover overlapping rules. Keep the GitHub integration connected. CI requests a one-time review of each current, ready human revision, including a failed framework check. [Review instructions](../REVIEW.md) guide the reviewer. The job has no write access to the repository.

Configure a GitHub environment named `devin-review` restricted to the `main` branch. Set its variable `DEVIN_ORG_ID` to the organization ID and its secret `DEVIN_API_KEY` to the key of a dedicated [organization service user](https://docs.devin.ai/api-reference/authentication). Select a role with [ViewReview](https://docs.devin.ai/api-reference/v3/pr-reviews/get-organizations-pr-reviews) and [UseReviewManual](https://docs.devin.ai/api-reference/v3/pr-reviews/post-organizations-pr-reviews). The review job checks for an existing review at the exact revision, rechecks the PR and validates the revision Devin returns. Devin selects the latest commit when it accepts a request. If a push races that request, the job reports the mismatch. Recheck the latest run.

## Follow a run

1. Opening, updating, reopening or marking a PR ready starts `verify`. A newer push cancels obsolete work for that PR. The read-only `report` job checks out the protected base and examines the proposed merge tree as Git objects. It checks paths, modes, sizes, canonical bytes, identities, constraints, dependency and gain evidence before starting proof setup.
2. A pure addition runs the pinned Rattle, AnTT and Lean checks and exercises its bindings. The `framework` job runs lint and verification for protected changes and is skipped on pure library additions. Both required checks use the Graphide runner.
3. The [trusted workflow](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run) resolves the unique ready PR and repeats classification from the protected checkout after verification. A human-owned change goes to the review job. Only a successful machine submission can enter the isolated proof check and receive a receipt. It ignores candidate scripts, caches, labels and uploaded artifacts.
4. Only `publish` receives repository write access. It revalidates the receipt, PR, head tree, verification run and attempt, branch rules and current base. The [merge request](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request) pins the head SHA and squash method. GitHub enforces branch currency. Publication checks the resulting parent and tree. Use the receipt digest, checker identity and run attempts in the commit message to correlate the result with the proof log.

Inspect the actual landed tree after a timeout before retrying. A changed base requires updating the branch and rerunning verification. A merged declaration becomes searchable when the new snapshot loads. Running installations retain their selected plans.

## Protect publication

Keep the pinned repository identity, strict GitHub Actions checks, [owner review](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners), stale approval dismissal, resolved conversations and squash-only merges. Disable bypasses, force pushes and deletion. Confine the owner exception to direct library packages. Review protected changes as the repository owner. The library publisher cannot merge them, including when the owner is the author.

Run the library proof and reference exercise inside a fresh Bubblewrap namespace on Linux x86-64. The runner needs unprivileged namespaces, Bubblewrap 0.9 or newer, util-linux, Git and system Python 3.11 or newer. CI installs Bubblewrap from the runner’s Ubuntu repositories if absent. The sandbox receives the protected framework, Git objects and pinned tools read-only, a private network namespace, limited process resources and empty temporary storage. It receives no GitHub token or action output file. A setup failure stops admission.

Use independent ephemeral jobs on the `graphide` Linux x64 label. Confirm [runner isolation](https://graphide.com/docs/security/), disable check skipping, and avoid shared writable caches and deployment credentials. No GPU or resident server is required. After preflight the dedicated download step retrieves the [pinned compiler](verification.md#build-a-server-wheel) with read-only access. The next step validates both digests and builds the EVOLVE proof tools. To select a prequalified read-only kit set both repository variables `EVOLVE_KIT_DIR` and `EVOLVE_KIT_ID`.

Before opening submissions, confirm one real contribution completes the full sequence and that prior lookups still resolve. To halt publication, set `EVOLVE_ADMISSION_PAUSED=true`, disable the admission workflow and cancel pending jobs. Check for a merge already in progress. If the resulting parent or tree differs from the receipt, keep publication suspended and investigate.
