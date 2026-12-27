# Start a project of your own

From an empty repository on GitHub to a library that machines add to, and that others can use if you want
that. Every command of the first four steps is run by EVOLVE's own tests, as it stands here.

You need Linux on x86-64 with `bash`, `git`, `jq`, `curl`, `tar` and `zstd`, and [`gh`](https://cli.github.com),
signed in with `gh auth login`. Start in a clone of your repository.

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
evolve/evolve init library contract/plan
```

```sh
evolve/evolve toolchain ~/.local/share/evolve/toolchain VelobyteAI/EVOLVE
```

`init` writes `evolve.host`, which names your library and your contract, three workflows, and `library/SHARE`.
Nothing in it sends anything about your repository to us.

**Projects share by default.** `library/SHARE` makes every package in `library` public under the Apache License 2.0,
those that you add later as well, and those in a pull request that is never merged. It takes effect only after
[step 6](#6-share-it-if-you-want-to). To keep your packages private, delete the file now. `init` does not write it again.

The toolchain is Rattle, which does the proving. You fetch it once for all your projects.

## 3. Add a first package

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
`(verified first_join)`. Change the statement to something false and it refuses.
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

`out` now holds the source, the proof and the program. It does not belong in the repository.

## 5. Let the machine merge

Put the contract, `evolve.host`, `library/SHARE`, the submodule and the workflows on your default branch, and the package
into a pull request:

```
printf '/out\n' >> .gitignore
git add .gitignore .gitmodules evolve evolve.host contract .github library/SHARE
git commit -m "Bring in EVOLVE" && git push -u origin HEAD
git switch -c first-join
git add library && git commit -m "Add first_join" && git push -u origin first-join
gh pr create --fill
```

Before that works, once:

- Turn on Graphide for the repository. [Its pages](https://graphide.com/docs) say how: sign in, connect GitHub, choose the
  repository and name an organization there. Its runners do the proving. It gives each organization some minutes
  a month for free and charges for more. It may ask you to wait for approval, or for a card. You can use runners of your own instead,
  see [Admission](admission.md#use-it-in-another-repository).
- Under Settings, Actions, General, allow actions and reusable workflows from other owners.

The pull request is proved, and merged if it only adds packages that hold. A comment says what was decided and why.
To stop one, turn it back into a draft.

## 6. Share it, if you want to

So far nothing has gone to anyone but GitHub and the runner. One more step puts your packages into the library that all
projects can take from:

```
evolve/evolve graphide
```

**Read what it prints before you commit its file.** It says what each run sends, to whom, and for how
long it is kept. It also says whether `library/SHARE` is there. With it, your packages are shared. Without it their source is not sent, and the check still runs.
Share a library when it holds something that others can use, and not for `first_join`.
Commit the file to your default branch.

**From then on, a pull request shares its packages as soon as Graphide passes it, also if you never merge it.** They appear in
[the library](https://evocompiler.com/network/library) about a minute after that run.

For now evocompiler.com lists only packages of accounts that VelobyteAI has let in. [Open an issue](https://github.com/VelobyteAI/EVOLVE/issues)
with the name of your repository to ask for that. Until then what it sends arrives there and stays private. What is listed was proved and
checked by Graphide. Nobody else has looked at it, so the library's word is Graphide's word.

## 7. Search what others shared

```
evolve/evolve find -p contract/plan
evolve/evolve fetch library NAME
```

The site answers `find` for projects of accounts that were let in, and for those that share a package and were
measured. Others can use `fetch`, which works for everyone.

`find` asks which shared packages speak of the same things as your problem. It prints
[what it sends](guide.md#ask-what-others-found-for-your-problem) and asks through a workflow of your
repository, so `gh` starts a run there and reads the answer from it. In a public repository everyone can read that run.

`fetch` without a name lists everything that is shared and says nothing about you. With a name it takes that package and all it
uses, proves them on your machine, and only then adds them to your library. So you do not have to trust us, whoever
wrote it or whoever checked it. It needs `bubblewrap`. On Ubuntu that needs [one setting](guide.md#give-ubuntus-bwrap-a-sandbox) by
whoever administers the machine.
Send what it added as a pull request, like a package of your own.
