# Private repository admission

**Review checkpoint.** Local verification and an isolated Git rehearsal
exercise the implementation. No live private admission or publication was
performed for this revision. Leave automatic publication disabled pending
owner review and an authorized hosted trial.

## What the controller does

1. [EVOLVE checks](../.github/workflows/verify.yml) runs structural checks,
   the controller tests and a scope preflight on the PR. A same-repository
   addition gets a [preview](../framework/ci/preview.mjs) against the base
   framework in isolation. Other local changes run the library tests.
   A failed ordinary check fails the required report. When only library
   files change outside the additive route, [review](../framework/ci/review.mjs)
   also requires the configured owner's current approval on this exact head.
   Review events can refresh this check. The PR job has read access.
   A pass triggers an independent decision.
2. [EVOLVE private admission](../.github/workflows/admit.yml) runs on
   completion of the named workflow. It checks out the default-branch
   revision, fetches the PR head as Git objects and checks its exact SHA.
   It uses the controller, framework and comparison library from the base.
   Only the first successful `pull_request` attempt for one same-repository
   PR is eligible. A review event cannot trigger automatic admission.
3. [Transition](../framework/ci/transition.mjs) compares complete Git trees.
   All existing paths must retain their mode and object. Only regular
   non-executable blobs in entirely new `library/Name/` folders with
   recognized package filenames qualify. The comparison base must be an
   ancestor of the head. The current limits are 256 new files, 512 KiB per
   file and 2 MiB total. Other changes require human review. A failed
   validation cannot produce an automatic decision.
4. [Sandbox](../framework/ci/sandbox.mjs) provides the trusted framework,
   library, kit and candidate in read-only mounts. Bubblewrap creates
   isolated namespaces, clears the environment, drops capabilities and
   provides writable scratch. The child runs the same `verify` command
   described in [Contributing](../CONTRIBUTING.md). This stage does not
   pass GitHub credentials to the candidate. Protect the runner itself
   with job isolation, resource controls and disposable workspaces.
5. [Publication](../framework/ci/publication.mjs) binds the result to the
   policy, identities, trigger and controller runs, PR, base, head, tree,
   files, evidence hash and timestamps. A separate job with write access
   fetches the candidate again, reconstructs the exact transition and blob
   manifest, and revalidates the tree, repository, PR, branch, both workflow
   runs and effective protections. The first trigger attempt must show one
   successful job for each required check on the designated runner label,
   for this exact head. It asks for a squash pinned to the
   expected head. It checks the resulting tree and sole parent and records
   the receipt and its hash in the commit message. `./evolve history` can
   read those records. It does not authenticate their authorship.

The ten-minute budget starts at the triggering verification run's creation
time. It includes queueing, setup, both verifications and time between
jobs. Both runs must be first attempts. The
controller checks the budget again before submitting the merge and reserves
five seconds for publication. Job timeouts alone do not enforce this budget.
A timeout, stale base, missing field, failed check or invalid proof gives
no automatic approval. Rebase onto the current base and submit a fresh
candidate. Retain failed evidence.

## Operator prerequisites

The installed policy is [policy.json](../framework/ci/policy.json). The
repository name, IDs, branch, ruleset, required checks and budget are
installation-specific. The private exception accepts no fork or public
repository. It does not depend on independent vendor-signed receipts.
This implementation has no public publication route.

Before enabling a reviewed installation, its owner needs to do the following.

- [Sign up for Graphide](https://graphide.com/signin/?intent=start&next=/dashboard/)
  and enable isolated, ephemeral Linux runners with the `graphide` label
  and working unprivileged bubblewrap namespaces. Follow [setup](setup.md)
  for a pinned cold install or a reviewed read-only kit and
  `EVOLVE_PREPARED_ANTT_SHA256`. Keep the PR, controller and publisher
  separate, without a writable shared cache or any reusable job credentials.
  Confirm a fresh set of jobs finishes within the overall budget.
- Review the controller identity, workflow paths and pinned checkout action.
  Enforce strict, current Actions checks `framework` and `report`, linear
  history, squash merges, deletion and force-push protection, code-owner
  review, stale-review dismissal and resolved conversations. Verify no
  bypass privilege applies to the publishing identity.
- Inspect [CODEOWNERS](../.github/CODEOWNERS) and **all** identities able to
  write or merge. Its exemptions for package files also match edits inside
  existing packages. The additional report check for library-only edits uses
  `reviewerId` from the installed policy. Protected and mixed changes rely on
  host code-owner enforcement. The controller never publishes them. Verify
  that a manual path cannot substitute a candidate-controlled green job or
  use a dismissed review. These are host prerequisites.
- Only after that review, the required Actions variables are
  `EVOLVE_PRIVATE_PUBLISH` set to the decimal repository ID and
  `EVOLVE_STRICT_NO_BYPASS` set to `1`, with `EVOLVE_ADMISSION_PAUSED`
  explicitly set to `false`. Missing values stop publication.
  `EVOLVE_STRICT_NO_BYPASS` is an operator attestation. The controller cannot independently establish every bypass
  configuration. To pause, set `EVOLVE_ADMISSION_PAUSED` to `true`, remove
  the publishing opt-in and cancel pending publisher jobs. A running job
  may have already read its environment or submitted a merge.
- Reusing this machinery in another project requires an owner-reviewed
  policy, repository identities, branch protections, workflow paths,
  workload definitions, tool distribution and ownership rules there.
  Copying this tree confers no publisher credentials or consent.

### Reuse from another private project

The [controller](../.github/workflows/admit.yml) also accepts
`workflow_call`. Install the reviewed framework and project-specific
policy in the other repository. Keep the triggering workflow name, check
names and filenames consistent with the policy checks above. The caller's
reviewed default branch supplies the tools and base library. Use
`.github/workflows/admit.yml` as the caller, replacing `REVISION` with a
reviewed full commit ID. Enable runner access through
[Graphide signup](https://graphide.com/signin/?intent=start&next=/dashboard/).

```yaml
name: EVOLVE private admission
on:
  workflow_run:
    workflows: ["EVOLVE checks"]
    types: [completed]
permissions: {}
jobs:
  decision:
    if: github.repository == 'OWNER/PROJECT' && github.event.repository.private
    uses: VelobyteAI/EVOLVE/.github/workflows/admit.yml@REVISION
    permissions:
      contents: write
      actions: read
      pull-requests: read
```

Provide the pinned release or an independently reviewed prepared kit. The
reusable workflow fixes the runner to `graphide` and narrows the verifier
job to read access. A real cross-repository invocation needs its own
qualification before enablement.

## What to inspect in an authorized trial

Keep publication paused while confirming the actual protected revision,
job identities, rejected cases and verification time. Authorize a single
controlled live trial separately. Use a new agent-authored additive
submission against the approved base. Capture
the trigger and controller payloads, trusted source revision, installed
policy, evidence and elapsed time. Verify the actual commit's parent and
tree. Open a clean checkout of that commit. With no additional registration
or extra library flag, confirm that discovery reports the new contribution,
pin it and exercise the checked image. For an index change, compare the
old and new executable digests, tables and corresponding discovery answers.

Also check the hosted behavior for concurrent changes, new base commits,
new head commits, stale attempts, protected edits, denied credentials and
expired budgets. A response lost after sending a merge request has an
unknown outcome. Inspect the actual PR and branch before any further
publication. A mismatch detected after the write needs human investigation.
There is no transaction here that can undo that write. Require evidence of
a real private squash and of use from the fresh merged tree before broad
autonomous submission.

The merge request includes a head SHA. Its base protection relies on the
host's strict up-to-date rules and lack of bypass. See GitHub's
[merge endpoint](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request)
and [protected branch behavior](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
The controller is operational code outside the AnTT proof. An admission or
merge does not activate an installation, authorize external effects or
enable any telemetry.
