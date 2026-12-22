# Operate admission

A pull request that only adds new packages is verified and merged by a machine.
Every other pull request waits for a person. This page says how to turn that on,
what the machine does, and how another project can use the same workflow.

## Turn it on

1. [Create a Graphide account and connect GitHub](https://graphide.com/signin?next=/dashboard/),
   then switch this repository to Graphide in its dashboard. The workflows ask for
   the runner label `graphide`. The runner needs Bubblewrap and unprivileged user
   namespaces, and it has to be made for one job and discarded: `verify` runs a
   pull request's own code on the same label.
2. Protect `main`: require a pull request, require review from code owners with
   no further approvals, and allow squash merges. [`CODEOWNERS`](../.github/CODEOWNERS)
   gives everything an owner except `library/`, which is what lets the machine
   merge a new package. It also means that GitHub does not hold a change to an
   existing package for the owner: the machine never merges one, and a person
   with write access can.
3. Give the workflow token permission to write contents and pull requests.
4. Optionally set the repository variable `EVOLVE_SDK_DIR` to a directory on the
   runner that holds the pinned toolchain and that jobs cannot write. Without it
   each run downloads the toolchain from this repository's release, about 500 MB.
   Either way every file of the toolchain is checked against the pinned manifest
   before anything is built.

To stop publication, set the repository variable `EVOLVE_ADMISSION_PAUSED` to
`true`. Pull requests are still verified and nothing is merged.

## What happens to a pull request

`admit` runs on every pull request against the default branch that is opened,
updated, reopened or marked ready. It runs the workflow and the framework of
`main`, never those of the pull request, and has ten minutes for everything
below.

1. **Lane.** `evolve lane` reads the change as Git objects. It takes the machine
   lane only if every file is added, is a plain file of at most 256 KiB, and is the
   `package.evolve`, the `src/lib.rt` or a `specs`, `proofs` or `lemmas` `**.antt`
   of a package that `main` does not have and did not have where the pull request
   branched. Those are exactly the files that the prover reads. Anything else is
   left for review, with the reason in a comment.
2. **Screen and judge.** `evolve lint` checks the form of the sources in under a
   second: no comments, nothing left unproved, no framework file that names a
   package. The engine checks that each entry is in canonical form
   and says what it adds. A package with nothing new, whose entries no claimed gain grounds, or that restates something
   known, is left for review before any proof runs.
3. **Prove.** Rattle builds each package on the packages it uses, proves the
   generated binding crate, and reaches a verdict on a program linked with all of
   them, and proves the gains that the package claims against the library of the base. This runs in a sandbox with no network, no credentials and a read-only
   view of the checkout. An implementation of a term that the library can already
   compute is then measured against the one in use, in the same sandbox, and is
   left for review unless it wins.
4. **Publish.** The job merges the pull request by squash at the head commit
   that it verified, only if the launcher confirmed every package, `main` has not
   moved since step 1 and the pull request still targets it. Afterwards it checks
   that the merge's parent is the `main` it verified against and that the merge's
   tree is the tree it verified.

If `main` moves during a run, the job starts again from step 1 against the new
`main`, up to six times. Crates that did not change are not rebuilt. If the
framework itself changed, the job stops, and running it again uses the new one.

A refused pull request stays refused: a failed proof never moves a change to an
easier lane. A new push starts a new run, and an earlier result decides nothing.

`verify` runs on pull requests that touch anything outside `library/`, on a push
to `main` by a person, and when started by hand. It rebuilds the engine, verifies
every package, replays the scenarios and runs the admission trial, from the tree
it is given. It has read access only. GitHub starts no workflow for a merge that
a workflow's own token made, so a machine admission does not start it.

## Use it in another project

`.github/workflows/admission.yml` is a reusable workflow. A project that carries
`evolve`, `framework/` and its own `library/` calls it from a workflow of its own,
which decides the repository, the permissions and the variables:

```yaml
on:
  pull_request_target:
    types: [opened, synchronize, reopened, ready_for_review]
permissions: {}
jobs:
  library:
    if: github.repository == 'OWNER/PROJECT'
    permissions:
      contents: write
      pull-requests: write
    uses: VelobyteAI/EVOLVE/.github/workflows/admission.yml@COMMIT
    with:
      runner: graphide
      toolchain_repository: OWNER/PROJECT
```

Name the repository in `if`, so that a fork does not inherit the lane. Pin the
workflow to a commit. `runner` takes any label whose runners meet step 1 above.

## Know its limits

- **One base at a time.** A run verifies against one `main`. When many pull
  requests arrive together, each merge makes the others verify again, which costs
  seconds each and bounds the lane at roughly one admission per run. A merge
  queue would lift this, and the workflow does not use one.
- **GitHub's merge is not conditional on the base.** The job checks `main` just
  before merging and checks the result just after. If another merge lands in
  between, the job fails with `MERGED A TREE THAT WAS NOT VERIFIED`, and what
  landed stays until a person acts: start `verify` on `main` by hand. Two pull
  requests that add different packages still leave a set of packages that were
  each proved. Two that add the same package with different files can merge into
  a package that nobody proved. Requiring branches to be up to date before
  merging, or a merge queue, closes this, and the workflow does not assume
  either.
- **Two concurrent pull requests can add the same knowledge.** Each is new
  against the `main` it was judged on.
- **The verdict is the prover's.** [What EVOLVE proves](trust.md) says what that
  rests on.
- **A merge changes the library and nothing else.** No program that is already
  realized or running is rebuilt, replaced or restarted.
