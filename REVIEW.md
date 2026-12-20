# EVOLVE review scope

Review changes to the protected side of this repository, including the framework, its tests and proof rules, CI, build inputs, documentation and deployment examples. Report concrete regressions on the relevant protected lines. The repository owner handles approval.

Leave automatic contributions to the independent admission workflow. If all changed paths belong to the machine-reviewed declarations role, skip review, findings and suggested edits even when CI fails. Never approve, edit, resolve threads or merge on behalf of that workflow.

Review mixed PRs. Check that a change to any protected path stays in the owner lane, that prior selections continue to resolve, and that callers cannot change an existing contract or gain authority through a package. Flag any change or removal of historical declarations. See [the specification](SPEC.md) and [the review process](docs/architecture.md).
