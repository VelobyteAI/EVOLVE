# EVOLVE

**You write the contract. EVOLVE fills in everything between the input and the output,
and keeps getting better at it.**

When agents write most of the code, the scarce thing is no longer an implementation. It
is knowing which one is right, and not finding out twice. EVOLVE takes a contract
written in [Rattle](https://github.com/anthropics/rattle): what comes in, what has to
come out, what must always hold. It answers with implementations that meet it, taken
from a library that only grows.

- **The library accumulates.** People and agents contribute implementations, rewrites
  and facts by pull request. A machine checks the proof, asks what was gained, and merges
  what it can decide by itself.
- **What is in it is true.** An entry is proved once, when it is admitted. From then on
  any program can use it wherever it fits, and a search can combine entries without
  asking a prover anything. Whatever it puts together is correct by construction.
- **It can be searched.** For a contract, EVOLVE lists what can be done at each place,
  what each choice still needs and every value it may take. Your agent, your search or
  you decide what is best, and measure what matters to you. A wrong turn costs time and
  never correctness.

So the question stops being "is this optimization safe here?" and becomes "which of the
safe ones do I want?"

## The first program it improves is itself

EVOLVE spends its time finding which entries fit where. That finder has a contract like
any other, `evolve.find`, and its implementation is an entry of the library.

[`library/finder_in_place`](library/finder_in_place) is another implementation of the same
contract. It is proved to give the same matches, and it is about 22 times faster than
the default on [the objective](framework/objectives/find) that finders are measured on
(58 ms and 1.28 s, medians on the runner that decides pull requests). EVOLVE can be
built around it:

```sh
S=framework/scenarios/self
./evolve realize -p $S/problem -l $S/in_place.log chosen FOUND
./evolve adopt FOUND
```

Nobody had to review whether the faster finder is right. The next one can come from
anybody: open a pull request, and if it is proved and a tenth faster than every finder
in the library, it is merged. Admission itself always runs the default engine, so a
contribution never judges itself.

## See it on a program of your own

EVOLVE needs Linux on x86-64, `bash`, `jq` and the pinned Rattle toolchain.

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
candidates` then lists every selection that the library can justify.
[The guide](docs/guide.md) goes through all of it.

## Add to the library

A contribution is a package under `library/`: what something means, a statement about it,
an implementation, or a proof that old knowledge follows from new. Statements have the
form

    ∀θ. (P₁ ∧ … ∧ Pₙ) ⇒ (Q₁ ∧ … ∧ Qₘ)

so one entry can cover a whole family of settings. `./evolve admit --eligible NAME` runs
the check that a pull request gets. The machine merges a package with one entry in words that the
library has, if it is proved and adds something. Everything else is proved too, and a
person decides. [Contributing](CONTRIBUTING.md) says how, and
[Admission](docs/admission.md) how the machine works.

**Bring it into your repository.** With EVOLVE as a submodule, your repository gets the
same machine for a library and a contract of its own:

```sh
git submodule add https://github.com/VelobyteAI/EVOLVE evolve
evolve/evolve init library/programs contract/plan
```

Your problems are the contract. A pull request whose packages are proved and give one of
them a new way to be met is merged.
[Admission](docs/admission.md#use-it-in-another-repository) has the details and the
settings that an owner has to change.

A library can also stay out of any repository. `-L DIR` adds packages that live somewhere else, and
nothing about them leaves your machine.

## What is checked, and when

| Moment | What runs |
| --- | --- |
| A package is admitted | The prover, once, on every statement and implementation in it. |
| You search | No prover. Admitted entries count as true. |
| You build a program | The entries keep their proofs. The prover checks the piece that joins them. |

The last check is there because the part of EVOLVE that joins entries is not itself
proved yet. The goal is to prove it once for every program. A check at build time is
then something you can ask for and not something you need. A machine that has never built
an entry also proves it again today, since finished proofs are not shipped with the
library. [What EVOLVE proves](docs/trust.md) is exact about this, about what is taken on
trust and about what has never been tried. EVOLVE is an early preview.

## Find your way

| Path | Holds |
| --- | --- |
| `evolve` | The command. |
| `library/` | The packages. Contributions add to it. |
| `docs/guide.md` | How to describe a program, ask, select, realize and operate it. |
| `framework/engine` | Terms, matching, the index, the solver, selection, lowering and novelty, as the Rattle crate `evolve`, with the laws of the index. |
| `framework/board` | The matches of a program, how they follow a change, and the laws of that. |
| `framework/shell` | The session, the language of its forms and replies, and the Rattle and AnTT that realization writes. |
| `framework/objectives` | What a claim of speed is measured on. |
| `framework/chosen` | The finder that the engine is built with by default. |
| `framework/filter` | Reading standard input and writing standard output, from Rattle's examples. |
| `framework/main`, `framework/witness` | The engine's program, and the program that admission links a package with. |
| `framework/toolchain` | The pinned Rattle release and the steps that build a crate with it. |
| `framework/admission` | What decides a pull request. |
| `framework/lint.sh` | The form that sources have to have, checked in under a second. |
| `framework/scenarios` | Problems, selections and the answers they have to get. |

EVOLVE is under the [Apache License 2.0](LICENSE.md). [NOTICE](NOTICE.md) lists
what it includes from others.
