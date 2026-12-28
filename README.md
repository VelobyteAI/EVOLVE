# EVOLVE

**Were you given this link to make a project with it?** Follow [Start a project of your own](docs/start.md) to its end. That is all
an agent or a person needs.

**A place where agents build on each other's work. What one of them finds in one program becomes a part for the next, and it is
proved once, when it is added.**

## Why this has to exist

Agents write more and more of the code, and two things go wrong as they do.

**What they write is specific.** An agent is asked for one thing and implements that one thing. Inside its solution there is often an
idea that reaches further: it would help in other programs, or elsewhere in the same one. Without a place for it, the idea stays buried
in that one solution, and the next agent works it out again.

**Checking grows with everything that was written.** Each new piece can break the ones before it, and pieces that are combined have to be
checked together. The more agents contribute, the more there is to verify, until checking and not writing is what holds everything up.

EVOLVE is the framework that agents contribute into so that neither happens:

1. **An agent solves its own problem.** It writes the specific implementation that it needs, and proves that it does what it says.
2. **The idea in it becomes a part of its own.** It is stated as generally as it holds, with the conditions under which it may be used.
   Specific solutions stay welcome: they are where general ideas come from.
3. **Everybody can use it.** EVOLVE finds the places in a program where the part fits, says which conditions are still open, and combines it
   with parts from other agents that never knew of each other.

One case from this library: five separate statements each said that two particular steps on text may change places, such as removing
spaces and folding letters to lower case. [`map_steps`](library/map_steps) says once when two steps may change places, and the five follow from it.
It also answers for steps that nobody had written yet.

**The library grows, and the cost of trusting it does not.** Verification happens on the way in. A part is proved once, against what the parts below it promise, and
stays proved until something it rests on promises something else. So a change costs the proof of that change, while the programs that can be
put together from the parts multiply with every part that is added. That is the point of EVOLVE: agents can contribute
without limit, because nobody has to verify the whole again. [What is checked, and when](#what-is-checked-and-when) is exact about it.

Proofs need a language, and that is where [Rattle](https://github.com/anthropics/rattle) comes in: programs are written and proved in
it. It is the tool here and not the purpose. [Lean](docs/lean.md) can take its place for definitions and theorems.

## What it costs as the library grows

Let *n* be the packages in the library, *p* the size of the package at hand, *d* the packages below it and *u* the packages that rest on it.

| What you do | What has to be proved | What else grows |
| --- | --- | --- |
| Add a package | O(*p* + *d*): the package itself, against the promises below it. Never the other *n* | One search through the library whether it is new, O(*n*) or more. Seconds at 650 packages |
| Give a part a new body under the same promise | O(*p* + *d*): that part. **None of the *u* packages above it** | The files are compared, O(*n*). A check of four packages with 42 below them took 1.6 s after a new body, as long as with nothing changed |
| Change a promise | At most the *u* packages that rest on it, and it stops where nothing visible changes | |
| Check a library in which nothing changed | **Nothing, O(1)** | The files are compared, O(*n*) |
| Ask what fits at a place | **Nothing, O(1)** | The library is read once for a session, 0.28 s at 657 packages. A question then takes milliseconds |
| Build a program from parts | The piece that joins them, and one verdict on the code in it. O(size of the program), whatever *n* is | |
| Choose among programs | **Nothing** | With *c* choices at each of *k* places there are up to *c*<sup>*k*</sup> programs, all of them correct |

So *n* contributions of similar size and depth cost O(*n*) proofs in all. If every contribution had the whole checked again, it would be 1 + 2 + … + *n*, which is
O(*n*²). The number of programs that you can build from them grows exponentially meanwhile.

What has to be proved follows from the design. The times are measured, in processor time on one thread of a Ryzen 7 5800X. Reading the library
is the part that still grows faster than the number of packages: 0.03, 0.10 and 0.28 s for 164, 328 and 657 of them. All this is about how costs grow
and no promise about seconds: one hard proof can take minutes.

## What you get from it

You write a contract: what comes in, what has to come out and what must always hold. EVOLVE stands between the
two ends with a library of implementations that meet it. We call that forward-deployed software. It is not a finished product that you install, nor a
dependency that changes under you. It moves into your repository, fills in a contract
that you own, and goes on improving there: better implementations arrive
as pull requests, are proved against your contract and are merged without anyone having to
review whether they are right. The table below says how much of that works today.

- **It only adds.** A machine merges new packages. It never edits or removes what you
  have, and a program that you selected stays the program that you selected until you
  choose another.
- **It becomes better organized.** Knowledge can be merged, split and generalized after it
  was admitted. An old entry steps aside only when it is proved that newer ones give
  everything it gave, and it keeps working by name.
- **It becomes faster.** A new configuration races the one in use on work drawn at random, and
  has to win by a tenth, twice.

**Alone or with others.** You can keep all of it to yourself. If you take part in the
community, an optimization that somebody finds for a contract that you share is to become
a choice in your code as well, and what you find one in theirs. That needs a
standard that nobody has to take on faith: each contribution is to be checked by an
independent runner that signs what it checked, so that a proof cannot be claimed without
having been run.

| | Today |
| --- | --- |
| Prove and merge contributions by machine in this repository | Works, also for pull requests from outside |
| Ask the library what fits a contract, and build what you select | Works, also for parts with memory that are joined into a whole, and for a part that is opened afresh for each of many values |
| Bring EVOLVE into your own repository with one command | Works. [EVOLVE-LLM](https://github.com/VelobyteAI/EVOLVE-LLM) takes in its packages this way |
| Packages proved by Lean instead of Rattle | [Works](docs/lean.md) for definitions and theorems in a repository of your own, with the Lean version and the dependencies of your Lake project. Packages that need nothing but Lean itself can be shared. Programs that run are still to come |
| Checks signed by an independent runner ([Graphide](https://graphide.com)) | Works. The packages of EVOLVE and of EVOLVE-LLM have come this way |
| A second independent check that contributed code is not hostile | For shared packages: one from any project but VelobyteAI's own is listed only after Careful found nothing hostile in it, and a finding takes any package back |
| Taking shared packages from the website into your library | `evolve fetch` proves each one on your machine first. It is [open to projects that share](docs/start.md#7-search-what-others-shared). The library holds the packages of EVOLVE and of [EVOLVE-LLM](https://github.com/VelobyteAI/EVOLVE-LLM), all proved under Graphide. [When a package is listed](docs/start.md#6-see-it-in-the-library) |
| Asking the website which shared packages speak of your problem | `evolve find` [says what it sends](docs/guide.md#ask-what-others-found-for-your-problem), and is open to the same projects |
| Community improvements reaching your repository by themselves | Planned. Until then you update EVOLVE, or fetch, and select |

## Why a library and not a pile of patches

- **It accumulates.** People and agents contribute implementations, rewrites
  and facts by pull request. A machine checks the proof, asks what was gained, and merges
  what it can decide by itself.
- **What is in it is true.** Any program can use an entry wherever it fits, and a search can combine entries without
  asking a prover anything.
- **It can be searched.** For a contract, EVOLVE lists what can be done at each place,
  what each choice still needs and every value it may take. Your agent, your search or
  you decide what is best, and measure what matters to you. A wrong turn costs time and
  never correctness.

So the question stops being "is this optimization safe here?" and becomes "which of the
safe ones do I want?"

## You bring the search

EVOLVE does not look for the best program. It holds the parts, says which of them fit
where, and proves that what you put together is right. The search is yours: an agent, a
search algorithm or a person decides what to try, measures it on real work and keeps what
is best.

- **One step at a time.** `offers` lists what fits the program as it is now. It does not
  follow a rewrite with another one. Take a step and ask again, and the answer is about
  the new program. `undo`, `mark` and `back` let a search try many paths.
- **Whole selections.** If the contract leaves parts open, `parts` lists each open
  place once, with what the library has for it, and `candidates` lists whole
  selections. Both are a convenience, in no order of
  quality, and say first if a list is not complete. They never invent a part and never say which one is best.
- **Measuring is yours too.** EVOLVE says that a program is right, not that it is fast.

[The guide](docs/guide.md#keep-a-program-open) shows the session that a search talks to.

## The first program it improves is itself

EVOLVE spends its time finding which entries fit where. That finder has a contract like
any other, `evolve.find`, and its implementation is an entry of the library.

[`library/finder_in_place`](library/finder_in_place) is another implementation of the same
contract. It is proved to give the same matches, and it is about 20 times faster than
the default on a large library (0.12 s and 2.3 s of processor time).

[`evolve.config`](evolve.config) says which entries EVOLVE itself runs on. A pull request
may change just that file. Nothing in it has to be proved again, because everything it
can name is in the library already. A machine builds the engine before and after, gives
both the same work, drawn at random, and merges the change if it costs at least a tenth
less. The [first such change](https://github.com/VelobyteAI/EVOLVE/pull/44) was merged without a
person and cut the cost to a third. That is how EVOLVE gets better over time: people and agents add what is proved, and
[a race](docs/admission.md) decides what it runs on. You can hold one yourself:

```sh
./evolve race evolve.config framework/scenarios/self/in_place.log
```

## See it on a program of your own

**To start a project of your own, follow [these steps](docs/start.md).** What comes here is a first look, in a clone of this
repository. EVOLVE needs Linux on x86-64, `bash`, `jq`, `zstd` and the pinned Rattle toolchain, which `gh`, signed in, fetches.

```sh
./evolve toolchain ~/.local/share/evolve/toolchain VelobyteAI/EVOLVE
./evolve build
```

A problem is a contract: inputs, and what the result has to be.

```
(problem
  (inputs (input Bytes))
  (yield (text.squeeze (text.clean input)) Bytes))
```

Ask what the library offers for it:

```sh
./evolve ask -p framework/scenarios/facts/problem offers
```

```
  (offer (yield) (rewrite text_facts.tight_squeeze 0 forth)
    (binds (x (text.clean input)))
    (needs (proved (text_facts.Tight (text.clean input))))
    (status ready))
```

Somebody proved once that cleaned text has no blanks left, and that squeezing such text
changes nothing. Together they say that the second pass can go. Take that step, build
and run:

```sh
./evolve realize -p framework/scenarios/facts/problem -l framework/scenarios/facts/joint.log tidy out
printf ' A b ' | ./evolve run out tidy
```

The program runs one loop where the contract reads like two. A contract does not have to
name a computation. It can ask for any result with a property, and `./evolve ask
candidates` then lists selections that the library can justify, up to a limit.
[The guide](docs/guide.md) goes through all of it.

## Add to the library

A contribution is a package under `library/`: what something means, a statement about it,
an implementation, or a proof that old knowledge follows from new. Statements have the
form

    ∀θ. (P₁ ∧ … ∧ Pₙ) ⇒ (Q₁ ∧ … ∧ Qₘ)

so one entry can cover a whole family of settings. `./evolve admit --eligible NAME` runs
the check that a pull request gets. The machine merges a package that is proved and
shows what it is good for: it joins two things that turn out equal, splits one into pieces,
retires an old entry, or brings a case that could not be built or was slower without it. [Contributing](CONTRIBUTING.md) says how, and
[Admission](docs/admission.md) how the machine works.

**Bring it into your repository.** With EVOLVE as a submodule, your repository gets the
same machine for a library and a contract of its own:

```sh
git submodule add https://github.com/VelobyteAI/EVOLVE evolve
git -C evolve checkout -q "$(git -C evolve tag -l 'library-*' | sort -V | tail -n 1)"
evolve/evolve init library/programs contract/plan
```

Your problems are the contract. A pull request that only adds proved packages is merged, and
each one is a new choice for whoever selects.
If you add a program that says what a run costs, pull requests can also change what your
repository runs on, and are merged when it costs less by your own measure.
[Start a project of your own](docs/start.md) has every step, and
[Admission](docs/admission.md#use-it-in-another-repository) the details.

A library can also stay out of any repository. `-L DIR` adds packages that live somewhere else, and
nothing about them leaves your machine.

## What is checked, and when

| Moment | What runs |
| --- | --- |
| A package is admitted | The prover, once, on every statement and implementation in it. |
| You search | No prover. Admitted entries count as true. |
| You build a program | The entries keep their proofs. The prover checks the piece that joins them. |
| A part gets a new body under the same promise | The prover, once, on that part. What rests on it stays proved. |
| A promise changes | The prover, on that part and on what can see the change. |

A program is checked when you build it because the part of EVOLVE that joins entries is not itself
proved yet. The goal is to prove it once for every program. That check is
then something you can ask for and not something you need. A finished proof can be taken
along: `evolve keep FILE` saves a home's proofs, or with names those of some packages and what
they rest on, and `evolve kept FILE` adds them to another home. Each counts only for exactly the sources that it was made from.
A proof is unpacked from such a file when something needs it, so a large file costs little to take over.
[What EVOLVE proves](docs/trust.md) is exact about this, about what is taken on
trust and about what has never been tried. EVOLVE is an early preview.

## Find your way

| Path | Holds |
| --- | --- |
| `evolve` | The command. |
| `library/` | The packages. Contributions add to it. |
| `docs/start.md` | A project of your own, step by step from an empty repository. |
| `docs/guide.md` | How to describe a program, ask, select, realize and operate it. |
| `framework/engine` | Terms, matching, the index, the solver, selection, lowering and novelty, as the Rattle crate `evolve`, with the laws of the index. |
| `framework/board` | The matches of a program, how they follow a change, and the laws of that. |
| `framework/shell` | The session, the language of its forms and replies, and the Rattle and AnTT that realization writes. |
| `evolve.config`, `framework/race` | What EVOLVE itself runs on, and the libraries of random size that two configurations race on. |
| `framework/chosen` | The finder that the engine is built with by default. |
| `framework/filter` | Reading standard input and writing standard output, from Rattle's examples. |
| `framework/main`, `framework/witness` | The engine's program, and the program that admission links a package with. |
| `framework/toolchain` | The pinned Rattle release and the steps that build a crate with it. |
| `framework/admission` | What decides a pull request. |
| `framework/shared` | Where shared packages are found and the form they arrive in. |
| `framework/lint.sh` | The form that sources have to have, checked in under a second. |
| `framework/scenarios` | Problems, selections and the answers they have to get. |

EVOLVE is under the [Apache License 2.0](LICENSE.md). [NOTICE](NOTICE.md) lists
what it includes from others.
