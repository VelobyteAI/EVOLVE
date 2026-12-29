# Work on EVOLVE

EVOLVE is a library of proved knowledge about Rattle programs and an engine that
answers questions about it. Read [the README](README.md) for the purpose,
[the guide](docs/guide.md) for the model and
[what it proves](docs/trust.md) for what the proofs cover.

## Start a project with it

If you were given this repository to build something with, and not to work on EVOLVE itself, this is your part.
Follow [Start a project of your own](docs/start.md) from its first step to its last, in the user's repository, and do not clone this
one to work in. It brings EVOLVE in, connects the project to the library that all projects share, contributes a package and
checks that it arrived. You need no further instructions for that.

- Say what the user asked for as a problem in `contract/`, and contribute a package that serves it.
  `text.twice` and `first_join` on that page are practice, and `first_join` is not to be shared.
- Contributed packages are shared publicly under Apache-2.0. [The page](docs/start.md#2-bring-evolve-in) says when to tell the user so,
  and when to ask first.
- Some steps only a person can do. The page [lists them](docs/start.md#what-only-a-person-can-do). Do everything else first, then ask
  for exactly those that are missing.
- You are done when [the check at its end](docs/start.md#8-check-that-it-worked) passes, and not when the files are written. If
  something is still missing, say what.

## Work in a project that has it

If there is an `evolve.host` above this directory, the project is built with EVOLVE already. What it computes goes through EVOLVE
without anybody asking for that:

- For anything that a contract of `evolve.host` covers, ask first what is there: `evolve/evolve ask -p CONTRACT offers`. Select from it
  before you write code.
- What is missing goes into the library that `evolve.host` names, as a package in a pull request. [Contributing](CONTRIBUTING.md)
  says how. It is proved and merged by the machine. Do not write that logic elsewhere.
- When your pull request is merged, clean up what you made for it. The machine deletes the branch on GitHub. Delete the local branch and
  its worktree yourself, after a look that nothing is left in them that is not merged. Leave those of others alone.
- For something new to compute, write a contract and [add it to the same repository](docs/start.md#a-second-goal-in-the-same-repository).
- What no contract can say, such as an interface or a deployment, is written as usual.
- The first command may build EVOLVE for some minutes. Let it finish. It happens once for a version.
- If there is a file `SHARE` in the library, its packages become public under Apache-2.0. [The terms](docs/terms.md) say more.
- If the project's `AGENTS.md` or `CLAUDE.md` does not link to this page, run `evolve/evolve init LIBRARY` with that library, and commit it.

### Never prove again what is proved

EVOLVE is correct by construction: a proof stands until something it rests on says something else. Checking everything
again shows nothing new and takes hours in a large library. The time a change takes should follow the change, and not the
size of the library.

- While you work, prove the one package that you change: `evolve/evolve admit NAME`. It proves what is missing under it and nothing else.
- A new body under the same contract costs one proof. A changed statement or definition reaches everything that uses it. So change bodies
  freely, and add a new statement beside an old one rather than changing it.
- The packages above see `specs/`, `lemmas/` and `proofs/Impls`, and nothing else of a package but its interface. So put a definition or a lemma
  that only your own proofs need into another file under `proofs/`. In `specs/` it has everything above proved again.
- EVOLVE says what it proves, and why: `(proves NAME: ...)`. If it names a package that you did not touch, and it is not that something it
  can see changed, stop and find out why before you wait for it.
- Keep the home of your checkout, `.evolve`. Two versions of a package stay there beside the newest, so going between branches proves nothing again.
  A new home starts from `evolve/evolve kept FILE` and never from nothing. `evolve/evolve keep NEW --beyond FILE` writes only what `FILE` lacks.
- If more than 40 packages that nobody named have no proof in the home, EVOLVE stops. That is a home without its kept proofs and no reason to
  prove them. `--from-nothing` does it all the same. Use it only if the person you work for asks for just that.
- `evolve/evolve check` goes through the whole library. From kept proofs it proves only what is missing. From nothing it proves everything,
  which is for a new toolchain or a doubt about the proofs themselves, and only on purpose. It is not a way to see whether a change is right.

The rest of this file is for work on EVOLVE itself.

## Add to the library

Follow [Contributing](CONTRIBUTING.md). One pull request adds one or more new
directories under `library/` and touches nothing else. Run `./evolve admit NAME`
until it passes, and `./evolve lane origin/main HEAD` to see which lane the
change takes.

- Write Rattle and AnTT as their own guides teach them: `skills/rattle/SKILL.md`
  and `skills/antt/SKILL.md` in the [Rattle repository](https://github.com/anthropics/rattle),
  at revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`. Neither is Rust, Lean
  or Agda.
- Never get a proof to pass by weakening a declaration, adding a premise that the
  work does not need, or stating a contract other than the declared one. If a
  goal stays open, say which and why.
- Build on what is there. `./evolve ask -p PROBLEM offers` shows what the library
  already knows about a term, and `./evolve ask admit NAME` says in a second
  whether your package adds anything.

## Change the framework

Everything outside `library/` is reviewed by a person. Before you ask for that
review, run all four. `run.sh` takes the names of scenario groups, or `1/3` for a third of them, and `trial.sh`
takes `lanes`, `measured`, `configured`, `hosted` or `raced`, so that parts can run side by side in homes of their own:

```sh
./evolve lint
./evolve check
bash framework/scenarios/run.sh
bash framework/admission/trial.sh
```

These two and the trial of Lean put a `gh` and a `curl` in front that refuse, so no test reaches GitHub or the network by mistake. A test that needs an
answer from one of them brings its own.

- The engine is Rattle. The command and the admission script are Bash. Add no
  other language.
- `README.md` and `docs/start.md` are read on main by people whose project stands on the newest release. They say only what that
  release does. What a change brings goes into them with the release that has it.
- Source files carry no comments. Names, contracts and the documents say what a
  comment would.
- Each module hides one decision. The modules of `framework/engine` whose
  functions have twins in `specs/` are specified by them: change both together,
  and keep the default tactic proving them equal.
- The laws in `framework/engine/specs/Laws.antt` and `framework/board/specs/Laws.antt`
  say what discovery promises. Change the functions under them and the laws have to
  hold again. Do not weaken one to pass.
- The engine proves nothing. Whatever it writes, Rattle has to check. Do not add
  a path by which a program or a statement is trusted because the engine said so.
- The scenarios and the admission trial run on the packages that
  `framework/scenarios/packages` lists, so that admitting a package cannot change them.
  Add one there only when a scenario needs it.
- A scenario's reply changes only when the behavior is meant to change. Record
  it with `bash framework/scenarios/run.sh --record`, and read the difference.
- A build empties a crate's outputs before it rebuilds the crate. Do not share
  `EVOLVE_HOME` with a job you do not trust.
