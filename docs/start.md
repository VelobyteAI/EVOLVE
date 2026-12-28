# Start a project of your own

From an empty repository on GitHub to a library that machines add to and that others can take from. Every command of the first four steps is run by EVOLVE's own tests, as it stands here.

You need Linux on x86-64 with `bash`, `git`, `jq`, `curl`, `tar` and `zstd`, and [`gh`](https://cli.github.com),
signed in with `gh auth login`, and `gh auth setup-git` so that `git` uses the same sign-in. Start in a clone of your
repository, as from `gh repo clone OWNER/NAME`.

Taking packages from the library also needs `bubblewrap`. This says whether it works on your machine:

```
bwrap --unshare-all --ro-bind / / true && echo works
```

If it does not, install the package `bubblewrap`. On Ubuntu it then needs [one setting](guide.md#give-ubuntus-bwrap-a-sandbox), by somebody
who may use `sudo`.

## 1. Say what you need

A problem is a contract: what comes in, and what has to come out. This one asks for the input, cleaned,
and then twice in a row:

```sh
mkdir -p contract
cat > contract/plan << 'EOF'
(problem
  (inputs (input Bytes))
  (yield (text.twice (text.clean input)) Bytes))
EOF
```

`text.twice` and `text.clean` are words of the library that EVOLVE brings along. You can add your own.
[The guide](guide.md#describe-a-program) says what else a problem can ask for.

## 2. Bring EVOLVE in

```sh
git submodule add https://github.com/VelobyteAI/EVOLVE evolve
git -C evolve checkout -q "$(git -C evolve tag -l 'library-*' | sort -V | tail -n 1)"
evolve/evolve init library contract/plan
```

```sh
evolve/evolve toolchain ~/.local/share/evolve/toolchain VelobyteAI/EVOLVE
```

The second command takes the newest release and not what was merged since. `init` says which release your project stands on.

`init` writes `evolve.host`, which names your library and your contract, four workflows, and `library/SHARE`. With them your
project takes part in the library that all projects can take from: **packages that you contribute are shared publicly under Apache-2.0**.
[The terms](terms.md) say what is sent and how to keep it private. Nothing is sent before you push.

**The project's own page for agents has to link to EVOLVE's**, or whoever comes later does not know how to build here. `init` adds that link to
`AGENTS.md`, or to the `CLAUDE.md` that is there, and leaves the rest of the file alone. It is a link and no copy: how to contribute is
written in EVOLVE, and your page says what is particular to your project. A project that was set up before gets it when you run `init` again.

- **In a public repository**, go on with that. If you do this for somebody, tell them so in one sentence.
- **In a private repository**, ask whoever it belongs to, unless they said already: "May the packages of this project be public in the
  shared library? Everything else in it stays private." If they say no, delete `library/SHARE`. Everything here
  works without it, but the shared library stays closed to the project.

The toolchain is Rattle, which does the proving. You fetch it once for all your projects. It takes 3.2 GB.
To keep it in another place, name that in the command and in `EVOLVE_SDK_DIR`, which has to be set in every new shell.

## 3. Try a first package

This package and the log of step 4 are for practice on your machine. The library holds the same statement already, as `text_twice`,
so do not share it. Step 5 takes a package of your own.

A package says something and proves it. This one says that a text twice in a row is that text joined to itself:

```sh
mkdir -p library/first_join/specs
cat > library/first_join/package.evolve << 'EOF'
(package first_join
  (use text)
  (know twice_joins ((x Bytes)) () ((same (text.twice x) (text.join x x)))))
EOF
cat > library/first_join/specs/Lib.antt << 'EOF'
from Rattle.text.specs use join, twice
from RattleGenerated.Prelude use List, ℕ, ◌≡◌
from std.Path use refl

pub twice_joins : (x : List ℕ) → twice x ≡ join x x
twice_joins x = refl
EOF
evolve/evolve admit first_join
```

The first time, this builds EVOLVE itself, which takes a few minutes. Then it proves your package and ends with
`(verified first_join)`. For this one it also says `known`, `decided by nothing` and `verdict review`, since the library has the statement already. Change the statement to something false and it refuses.
[Contributing](../CONTRIBUTING.md) says what a package can hold, implementations in Rattle included.

## 4. Choose, build and run

```sh
evolve/evolve ask -p contract/plan offers
```

This lists what fits your contract, your own package among it. Take a step by writing it into a log, and
build the program that you selected:

```sh
cat > contract/plan.log << 'EOF'
(log
  (rewrite (yield) first_join.twice_joins 0 forth))
EOF
evolve/evolve realize -p contract/plan -l contract/plan.log plan out
printf ' A b ' | evolve/evolve run out plan
```

`out` now holds the source, the proof and the program. It does not belong in the repository. Then clear the practice away:

```
rm -r library/first_join contract/plan.log out
```

## 5. Let the machine merge

Put everything that `init` wrote on your default branch, with the contract and the submodule:

```
printf '/out\n' >> .gitignore
git add .gitignore .gitmodules evolve evolve.host contract/plan .github
git add $(ls AGENTS.md CLAUDE.md 2> /dev/null)
[ ! -e library/SHARE ] || git add library/SHARE
git commit -m "Bring in EVOLVE" && git push -u origin HEAD
```

**Then look whether somebody has it already.** Up to release `library-20261228.20`, `admit` compares with your own library only, so it
calls a statement new that others have shared long ago. Later releases notice a package that says exactly what a shared one says, on a
connected machine, and do not prove it again. They do not notice the same thing said in another way, or built on another version of a
package. So look yourself in any case. In a project that shares, this connects the machine and lists all that is shared, once Graphide has passed that push:

```
evolve/evolve fetch library
```

It prints names. Look for those that could speak of what you want to say, and read such a package before you take it:

```
evolve/evolve fetch --unproved /tmp/look NAME
```

That puts its source into a new folder and runs nothing. `evolve find` starts from your problem instead and can miss what a name shows.
If it is there, [take it](#7-search-what-others-shared).

If not, write a package of your own in the form of step 3, about something your project needs, prove it with `evolve/evolve admit NAME`, and
put it into a pull request:

```
name=your_package
git switch -c "$name"
git add "library/$name" && git commit -m "Add $name" && git push -u origin "$name"
gh pr create --fill
```

The pull request is proved, and merged if it only adds packages that hold. A comment says what was decided and why.
To stop one, turn it back into a draft.

**"Left for review" means that the machine does not merge it and a person has to decide.** The comment gives the reason. Mostly it is one of these:

- *`NAME is OTHER under other names`*: your library has exactly this already. Close the pull request and use `OTHER`.
- *A file is changed that is not part of a new package*: put that into a pull request of its own, which somebody with write access merges.

A log that rests on your package goes to the default branch after the merge.

### What only a person can do

Each of these is needed once. Whoever does the rest should ask for exactly those that are missing.

- **Sign in to GitHub**, with `gh auth login`. Workflow files are only accepted with `gh auth refresh -s workflow`.
- **Turn on Graphide for the repository.** [Its pages](https://graphide.com/docs) say how: sign in, connect GitHub, choose the
  repository and name an organization there. Its runners do the proving. It gives each organization some minutes
  a month for free and charges for more. It may ask you to wait for approval, or for a card. You can use runners of your own instead,
  see [Admission](admission.md#use-it-in-another-repository). As long as it is off, the jobs wait and never start.
- **On Ubuntu, let `bwrap` make a sandbox**, if the test at the top of this page fails. `fetch library NAME` stops without it.
- **Allow workflows from other owners**, under Settings, Actions, General, if someone restricted them. A new repository allows them.
  `gh api repos/{owner}/{repo}/actions/permissions` says `"allowed_actions": "all"` if there is nothing to do.

## 6. See it in the library

**A pull request shares its packages as soon as Graphide passes it, also if you never merge it.** Your package is listed in
the library, for every project that shares, once Graphide has proved it and Careful has found nothing hostile in it.
Your project does nothing for the second check. No person has read what is listed.

## 7. Search what others shared

```
evolve/evolve find -p contract/plan
evolve/evolve fetch library NAME
```

The library is open to projects that share, so this works from the first time that Graphide passed your default branch, also before you
contributed a package. The first of these commands [connects your machine](guide.md#connect-a-machine), which takes a minute. It does
that through a workflow of your repository, with your `gh`, and again about once a month.

`find` asks which shared packages speak of the same things as your problem. It prints
[what it sends](guide.md#ask-what-others-found-for-your-problem).

`fetch` without a name lists everything that is shared. With a name it takes that package and all it
uses, proves them on your machine, and only then adds them to your library. So you do not have to trust us, whoever
wrote it or whoever checked it. It needs `bubblewrap`. On Ubuntu that needs [one setting](guide.md#give-ubuntus-bwrap-a-sandbox) by
whoever administers the machine.
Send what it added as a pull request, like a package of your own.

## A second goal in the same repository

A repository has one library, for all its goals. Write the new problem wherever you like and name it:

```
evolve/evolve init library sorting/contract/problem
```

This adds the line `contract sorting/contract/problem` to `evolve.host`. Commit that to the default branch. The new goal then has everything
the first one has: its packages go into the same `library`, are checked, merged and shared like the others, and both goals can use what the
other proved. If the project shares nothing, that stays so.

**Do not write a second `evolve.host` in a subdirectory.** Only the one at the top is read when changes are checked, merged and shared, and
EVOLVE says so when you work below it. If you have one already, with packages in `sorting/library`:

1. If there is a `library/SHARE`, the packages become public with this. In a private repository, ask first, as in [step 2](#2-bring-evolve-in).
2. Run `init` as above for each `contract` line of `sorting/evolve.host`. Copy its `run` lines too, with paths from the top of the repository.
3. Commit that to the default branch, without `sorting/evolve.host`, and stop setting `EVOLVE_HOST`.
4. Move the packages in a pull request: `git mv sorting/library/NAME library/NAME`. A name can be there only once.

All packages of a repository have one prover. A goal whose packages another prover proves needs a repository of its own to be checked and shared,
since neither prover can use what the other proved.

## 8. Check that it worked

```
name=your_package
git fetch && git grep -l evolve/AGENTS.md "origin/$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)" -- AGENTS.md CLAUDE.md
gh pr view "$name" --json state,mergedBy --jq '.state + " by " + .mergedBy.login'
gh run list --workflow graphide --branch "$name" --event pull_request --limit 1
evolve/evolve fetch library | grep "$name"
```

| It says | If not |
| --- | --- |
| `AGENTS.md` or `CLAUDE.md` | The project's page for agents does not link to EVOLVE's. Run `init` again and commit the file. |
| `MERGED by app/github-actions` | The comment on the pull request says why. If there is none and the jobs are `queued`, Graphide is not on for the repository. |
| `completed success` | `gh run view ID --log-failed` names the step that refused. |
| A line with your package, if there is a `library/SHARE` | The run is not through, or Careful has not finished with the package or found something in it. An exact copy of a package that your own library has is proved, but not listed. |

All four together mean that others can now find and take what you contributed. A project without `library/SHARE` is
done with the first three.
