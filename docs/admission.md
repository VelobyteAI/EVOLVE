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
3. Require the checks `report` and `framework` on `main`, and branches that are up to
   date. The publisher needs a token that can write actions, checks, contents and pull
   requests, also for a pull request from a fork.
4. Optionally set the repository variable `EVOLVE_SDK_DIR` to a directory on the
   runner that holds the pinned toolchain and that jobs cannot write. Without it
   each run downloads the toolchain from this repository's release, about 500 MB.
   Either way every file of the toolchain is checked against the pinned manifest
   before anything is built.

To stop publication, set the repository variable `EVOLVE_ADMISSION_PAUSED` to
`true`. Pull requests are still verified and nothing is merged.

## What happens to a pull request

`admit` runs from `main` and never on the event of a pull request, so one from a fork
gets the same treatment and none of its workflow files count. It wakes every ten
minutes and whenever `verify` is requested, takes up to four open pull requests
against the default branch that nobody has decided at their present head, in no
particular order, and runs the workflow and the framework of `main` on them. Its
comment records the head, so a new push is what starts a new decision. That also holds when
`main` moves: if a package was left or refused because another was missing, push
again once that one has landed, or have a maintainer start `admit` with the number.

1. **Lane.** `evolve lane` reads the change as Git objects. It takes the machine
   lane only if every file is added, is a plain file of at most 256 KiB, and is the
   `package.evolve`, a `src/**.rt`, a `specs`, `proofs` or `lemmas` `**.antt`, `case/problem` or `case/log`
   of at most eight packages that `main` does not have and did not have where the pull request
   branched. In a host there is no such limit on their number. A change to `evolve.config` alone
   takes [a lane of its own](#the-configuration-that-evolve-runs-on). Anything else is
   left for review, with the reason in a comment.
2. **Screen and judge.** `evolve lint` checks the form of the sources in under a
   second: no comments, nothing left unproved, no framework file that names a
   package. The engine checks that each entry is in canonical form
   and says what it adds. A package that restates something known, that
   is another one under other names, or that neither shows by itself nor by a case what it
   is [good for](../CONTRIBUTING.md#show-what-it-is-good-for), is left for review before
   any proof runs.
3. **Prove.** Rattle builds each package on the packages it uses, proves the
   generated binding crate, and reaches a verdict on a program linked with all of
   them, then tries the case that the package brings, if it needs one. This runs in a
   sandbox with no network, no credentials and a read-only view of the checkout, and ends
   after twenty minutes. A case that does not hold leaves the package for review.
4. **Publish.** A second job, which runs nothing from the pull request, takes the
   decision. It writes a merge commit of `main` and the head that holds exactly the tree
   that was verified, and pushes it. GitHub takes a push only if `main` is still the parent of
   that commit, so looking and merging are one step. If `main` moved and nothing changed that a
   verdict rests on, the new packages are put on top without another round: a proof is about a
   package and what it uses. `evolve stands` decides that. Added packages, documents, also the
   `.md` files of a package, the host's own code and packages that the new ones do not use, directly or further
   down, do not matter. EVOLVE itself, `evolve.host`, the files it names, a change to a package that is
   used, and one to a package under a selection that a `run` line names do.
   Where a rule of the repository refuses the push, as in this one, GitHub merges instead. If the branch is behind `main` it asks GitHub to update it. It goes on
   only if `main` is still the one verified against and the head's tree is the tree
   that was verified. It then reports the checks `report` and `framework` on that
   head, merges it by squash, and checks that the merge has that parent and tree.
   Then it deletes the branch of the pull request. The branch stays if it is in a fork, if it has moved since,
   or if another open pull request starts from it or goes into it. If it stays for a reason that you can act on, the comment says so.

To stop a pull request, turn it back into a draft or close it. The publisher looks at that once more
right before it merges, also when the round began earlier. Nothing is merged then, and a draft that is marked ready
again is decided again.

If `main` or the pull request moves in between, the publisher starts the workflow
again, up to six times. An open review thread also holds a merge back. When the
publisher updates a branch, GitHub may show a `verify` run that waits for approval and
turns red after the merge. It decides nothing: the publisher reported the checks for
that head. Only the first job sees the contribution, and its token can only read.

A refused pull request stays refused: a failed proof never moves a change to an
easier lane. A new push starts a new run, and an earlier result decides nothing.

`verify` runs on every pull request, on a push to `main` by a person, and when started
by hand. `report` checks the form of the sources and says which lane the change takes.
`framework` then waits for what the change needs, run side by side and with read
access only: the packages themselves, if it only adds packages, and otherwise every
package, the scenarios and the admission trial. So neither check is green before the
change was verified, also for someone who merges by hand. A package that is proved
and adds nothing passes, since a person may still want it. GitHub starts no workflow for a merge that a workflow's own token
made, so a machine admission does not start it.

A run that refuses a pull request or leaves it for review has done its work and succeeds.
The comment says what was decided. A run fails only if something is wrong with the lane
itself, so a red run is worth a look.

## Proofs that are kept

Nearly all of the cost of a run is proving what was proved before. A run on the default
branch therefore keeps its finished proofs in GitHub's cache, and every later run starts
from them: `verify`, the decision on a pull request, and the lane itself, which proves
what a merge added in a job of its own.

That job runs only when something that proofs rest on has changed: a package, EVOLVE itself or `evolve.host`. A merge that
changes only pages or tools leaves the kept proofs as they are. Packages that are new wait for the next full hour and are
then kept together; until then a run that needs one proves it itself. `evolve rests COMMIT` prints the name under
which they are kept, leaving out the packages that `COMMIT` does not have.

Where nothing is kept, after a new toolchain, a renamed default branch or a week without use, that
job proves the library anew. If half an hour is not enough, it keeps what is finished as
`evolve-proofs-part-*`, and its next run goes on from there.

A pull request cannot change what others start from. GitHub shows what a pull request
writes to the cache to that pull request alone, and the job that runs its sources in the
sandbox has no access to the cache at all. A kept proof counts only for exactly the same
sources. To prove everything from nothing, delete the entries `evolve-proofs-*` under
Actions, Caches, or run `./evolve check --from-nothing` in a home of your own. Without that option a command stops when more than 40
packages that nobody named have no proof in its home, since they were proved before and can be taken over. The jobs here set
`EVOLVE_FROM_NOTHING`, because they keep what they prove.

## The configuration that EVOLVE runs on

`evolve.config` is the log that selects EVOLVE's own engine. `(log)` is the default. A
pull request that changes nothing but this file proposes another selection from what the
library already holds, so there is nothing new to prove about its parts. The machine
builds the engine of both and runs them against each other:

1. After the pull request is made it draws work at random: one question from each group of
   scenarios, and three libraries of random size.
2. Both engines answer the same draw five times, in turns, within 60 s and 8 GiB for each
   question. They have to give the same answers.
3. The cost is what a runner is paid for: the larger of the processor time and twice the
   time on the clock.
4. The slowest round of the new one has to cost a tenth less than the fastest round of
   the old one, on this draw and again on a second.

The work and the cost are one program, `framework/race/cost.sh`. EVOLVE is the first user
of [what any repository can have](#let-it-improve-by-your-own-measure).

If the new one wins, it is merged and is what EVOLVE runs on from then on. Since every change has to
lower the cost by a tenth, two configurations cannot replace each other in turns. The
history is `git log -p evolve.config`, and the message of each merge holds the costs in
milliseconds. Others read it, so its form is kept:

```
Admit evolve.config (#44)

Verified against 66d64aa7ce878cdf43504cdf1de10f3d2aeb5ef3 by the admission workflow.

(heat (draw 138335) (old 810) (new 274))
(heat (draw 234126) (old 978) (new 298))
```

`./evolve race OLD NEW` does the same at home.

A change to the race itself or to what it draws from is reviewed by a person.

## Use it in another repository

[Start a project of your own](start.md) goes through this step by step, from an empty repository.

A repository that carries EVOLVE as a submodule has a contract and a library of its
own. Pull requests that add to that library are then verified and merged there in the
same way:

```sh
git submodule add https://github.com/VelobyteAI/EVOLVE evolve
git -C evolve checkout -q "$(git -C evolve tag -l 'library-*' | sort -V | tail -n 1)"
evolve/evolve init library/programs contract/reply contract/plan
```

`init` takes the directory of your packages and the problems that are your contract.
Run it again with further problems to [add goals](start.md#a-second-goal-in-the-same-repository).
It writes `evolve.host`, which names them, and `.github/workflows/evolve.yml`, which
calls the workflow of this repository at the commit of the submodule, `evolve-start.yml`, which starts it, and
`evolve-key.yml`, which runs only to [connect a machine of yours](guide.md#connect-a-machine) to the library. When a project starts it also writes `SHARE` beside
your packages and `graphide.yml`, with which [Graphide](https://graphide.com) checks and signs every pull request and every push to the default
branch and the packages are shared publicly. [The terms](terms.md) say what is sent, to whom, and how to keep it private. Neither
file comes back if you delete it. It then prints
the settings that only an owner can change. When a project starts it turns one of them on itself if `gh` may: GitHub then deletes the branch of every
merged pull request. A later run leaves that as you set it. Run it again after you move the submodule,
so that the workflow moves too. GitHub starts no workflow from a submodule by itself,
which is why there is a file to commit.

`evolve/evolve graphide` writes `graphide.yml` for a repository that brought EVOLVE in before `init` did that, or that deleted it.

| Line of `evolve.host` | Says |
| --- | --- |
| `library DIR` | Where your packages live. One line. |
| `contract PROBLEM [DEPTH]` | A problem with parameters that packages have to serve. `DEPTH` is how many statements may rest on each other to meet it, 3 if it is left out, so a contract for a whole is served by a package with a part. Any number of lines. |
| `run PROBLEM LOG COST [MARGIN] [advisory]` | What your repository runs on, and the program that measures it. See [below](#let-it-improve-by-your-own-measure). Any number of lines. |
| `prover NAME` | Who proves the packages, `rattle` if it is left out, or [`lean`](lean.md). One line. |
| `lake DIR` | For Lean: the Lake project whose Lean version and dependencies are used. One line. |
| `base MODULE` | For Lean: a module of that Lake project on which packages may [build](lean.md#build-on-the-modules-that-you-have). Any number of lines. |
| `definitions plain` | For Lean: a package that defines anything holds [plain definitions](lean.md#allow-plain-definitions-only) and nothing else. |
| `author LOGIN` | Someone whose pull requests are decided unasked, beside everyone with write access. `author *` means anyone. |

**The contract is the boundary, not a filter.** A pull request is merged if it only adds
packages, if every package in it is proved, and if the selections that your `run` lines name
still hold beside it. How many candidates a contract has never decides anything. A package that
is an exact copy of another under new names is left for a person. Nothing is asked about speed or use. What a merged package
adds is one more choice, and it changes nothing until you select it.

The comment says for each package which contracts have a [candidate](guide.md#ask) that cannot be
built without it. If none was found, it says whether the search had tried everything it can or stopped at a limit.
The search never invents a function, for instance, so a package may well have a use that it cannot find. Show that use by
bringing it along: `case/problem` and `case/log` in the package are a selection that needs it, as in
[Contributing](../CONTRIBUTING.md#show-what-it-is-good-for), and it is then treated like a candidate.
`evolve/evolve case NAME` tries it at home and asks the same: the selection has to hold with the package and
not without it, whatever else could solve the problem.
The search has a minute for each question and four in all, and building what it found has five. Then the comment
says that it stopped at its limit of `time`, and the decision goes on.
All of this is a remark and not a condition, so shared machinery and
small parts can come first and what uses them later. If there is such a candidate, it is
realized before the merge, and the comment says whether Rattle proved that whole program. If not, the package
is merged all the same, since it is proved itself, and nobody can build a program that Rattle refuses. The
check looks only at selections that the package takes part in, so it does not slow
down as the library grows.

### Let it improve by your own measure

The contract is the boundary that nothing can cross. What is better inside it is yours to
say. Add a line to `evolve.host`:

```
run contract/plan contract/plan.log tools/cost
```

`contract/plan.log` is the selection that your repository runs on, and `tools/cost` is an
executable of yours in any language. A pull request that changes only the log is then a
race between two selections that are both proved. EVOLVE realizes both, calls your
program on them in turns, five times each on two random draws, and merges the new one if
its worst cost is a tenth lower than the best of the old one, both times.

```
tools/cost OUT DRAW
```

- `OUT` is the realized program. The function is named after the problem, here `plan`. The
  directory is writable and stays between calls, so what is slow to build is built once.
  `evolve artifacts CRATE` finds the compiled files of that side.
- `DRAW` is a number. Choose the work with it, so that nobody can prepare for it.
- The first line of the output is the cost, a whole number, and lower is better. How
  several things count together is up to you. What follows on later lines has to be the
  same for both, for example the replies.
- An exit other than 0 says that a limit was crossed, for memory or quality for example.
  That selection has lost.

It runs in the same sandbox as the proofs: no network, no credentials and a read-only
checkout. All measurements together get fifteen minutes. A number after the program is
another margin in percent: take more if your measurements vary, and less if they do not.

**A cost can be wrong.** What is faster on one machine can be slower on another. End the
line with `advisory` until you trust it: both costs are posted, and a person merges.

A race can start from anybody's idea, since what the library holds is proved already. A
new package widens what can be selected, and a later pull request selects it.

**A decision starts by itself** when a pull request from a branch of the repository is opened, updated or
marked as ready, and pull requests do not wait for each other. `evolve-start.yml` does nothing but start
`evolve.yml` on your default branch with the number. Who can push a branch has write access, so nobody
needs to be asked. A pull request from a fork is taken by the timer.

**Strangers wait.** For an author without write access nothing is run until someone who
has it starts the workflow with the number of the pull request. EVOLVE's own repository
takes anyone.

**A certificate can be required.** Set the repository variable `EVOLVE_CERTIFIER` to an
address, and nothing is merged until `ADDRESS/OWNER/REPOSITORY/COMMIT` answers that this
exact head passed. No answer counts as no. It comes on top of the decision here and
never replaces it. It is off unless you set it.

**The base decides.** `evolve.host`, the contracts, the program that measures, the workflow and the
commit of the submodule are read from your default branch. A pull request that touches any of them is
left for a person.

## What waits for a person on purpose

A machine merges what is proved and says for itself what it is good for: it joins two
things that turn out equal, splits one into pieces, retires an old entry, or brings a case
that holds. It never searches for a use. In a repository with a contract of its own it does
not ask for a use at all, as above.

What a machine cannot tell is whether something will matter. A split into pieces that
nobody ever uses is merged, and so is an old thing in a new form that the cheap check for
repeats does not recognize. Neither takes anything away: nothing that could be built
before is lost, no default changes, and a later contribution can join the two. A
replacement that may be slower than what it replaces is left for a person.

Whatever is left for a person is still verified, and both required checks say so.

## Know its limits

- **A protected branch takes one at a time.** Where only GitHub itself may merge, each
  merge makes the others verify again, which costs seconds each. Where the publisher may
  push, packages that arrive together land one after another without that.
- **Require branches to be up to date, if you protect the branch.** GitHub's merge names the
  head and not the base. With `main` requiring up-to-date branches and the checks `report` and
  `framework`, GitHub itself refuses a merge onto a `main` that moved. If a rule keeps
  the publisher from pushing and this one is missing, the job finds out only just after, and fails with
  `MERGED A TREE THAT WAS NOT VERIFIED`. A branch without rules needs none of this.
- **Protect every branch, or keep only `main`.** An author can point a pull request at
  another branch. The publisher looks before each step and refuses, but GitHub's merge
  does not name the branch, so a change in that instant lands the verified package on
  the other branch. `main` is not affected.
- **Some branches only their author can update.** GitHub refuses the publisher if a fork
  does not allow edits by maintainers, or if the workflows on `main` changed since the
  branch was made. The comment then asks the author to update it.
- **Write access is trust.** Anyone who can push a branch can push a workflow that
  reports `report` and `framework` on any commit. The rules on `main` hold against
  people who cannot push, and a merge by hand is the word of whoever makes it.
- **Two concurrent pull requests can add the same knowledge.** Each is new
  against the `main` it was judged on.
- **The verdict is the prover's.** [What EVOLVE proves](trust.md) says what that
  rests on.
- **A merge changes the library and nothing else.** No program that is already
  realized or running is rebuilt, replaced or restarted.
