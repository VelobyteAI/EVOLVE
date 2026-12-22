# EVOLVE

EVOLVE is a growing library of proved knowledge about [Rattle](https://github.com/anthropics/rattle)
programs, and an engine that tells you what that library lets you do to a
program.

A contribution adds meanings, statements and implementations. Each statement has
the form

    ∀θ. (P₁ ∧ … ∧ Pₙ) ⇒ (Q₁ ∧ … ∧ Qₘ)

and comes with a proof that AnTT checks. Each implementation is a Rattle function
proved to compute a term of the library whenever its premises hold. The engine
answers questions about a program: which statements apply where, what each still
needs, which values a parameter may take, and how to run the result. It ranks
nothing and searches for nothing. A person, an agent or a search algorithm picks
the steps, and Rattle proves the program that the picks describe.

## Run it

EVOLVE needs Linux on x86-64, `bash`, `jq` and the pinned Rattle toolchain.

```sh
./evolve toolchain ~/.local/share/evolve/toolchain VelobyteAI/EVOLVE
./evolve build
```

`evolve toolchain` downloads the toolchain with the GitHub CLI. A copy from any
other source works too: point `EVOLVE_SDK_DIR` at it. EVOLVE checks its hashes
before every build, and nothing else needs an account or a network.

Ask what the library offers a program:

```sh
./evolve ask -p framework/scenarios/facts/problem offers
```

```
(offers
  ...
  (offer (yield) (rewrite text_facts.tight_squeeze 0 forth)
    (binds (x (text.clean input)))
    (opens)
    (needs (proved (text_facts.Tight (text.clean input))))
    (status ready))
  (offer (yield) (impl text.squeeze_loop)
    (binds (x (text.clean input)))
    (opens)
    (needs)
    (status ready))
  ...)
```

Take a step, then build and run the program that results:

```sh
./evolve realize -p framework/scenarios/facts/problem -l framework/scenarios/facts/joint.log tidy out
printf ' A b ' | ./evolve run out tidy
```

`out/tidy.run` is an executable that Rattle has proved to write
`text.squeeze (text.clean input)` for the input it reads. The step used a
statement about `Tight` strings to drop the second pass, so the program runs one
loop and not two.

## What the library holds

A package under `library/` declares three kinds of thing.

| Declaration | Says |
| --- | --- |
| `(mean NAME (BINDERS) SORT)` | `NAME` is a mathematical object of that sort, defined in AnTT. |
| `(know NAME (BINDERS) (PREMISES) (CONCLUSIONS))` | For every value of the binders, the premises give every conclusion. |
| `(impl NAME (BINDERS) (PREMISES) TERM SORT)` | The Rattle function `NAME` computes `TERM` whenever the premises hold. |

Nothing in the engine knows what a byte string, a fold or a block size is. A
`mean` can be a function, a property, a relation or a class of functions. A `know`
whose conclusion is `(same L R)` is a rewrite, usable in both directions at any
site that fits. A `know` with any other conclusion is a fact that premises can be
derived from. A binder that no site determines is a parameter of the step.

Only a proved equality replaces a term, and only where its premises are proved.
A one-way statement is a fact: it can satisfy a premise, and it never rewrites.

```
(package blocks
  (use text)
  (mean Size () (fn Nat Prop))
  (mean Lanes () (fn Nat Prop))
  (mean fold_tuned () (fn Nat (fn Nat (fn Bytes Bytes))))
  ...
  (know tune ((x Nat) (y Nat) (d Bytes)) ((Size x) (Lanes y) (le (mul x y) 32)) ((same (text.fold d) (fold_tuned x y d))))
  (know widen ((x Nat) (y Nat) (d Bytes)) ((le 16 x) (le 2 y)) ((same (fold_tuned x y d) (fold_wide x y d))))
  (impl fold_tuned_loop ((x Nat) (y Nat) (d Bytes)) () (fold_tuned x y d) Bytes)
  (impl fold_wide_loop ((x Nat) (y Nat) (d Bytes)) ((le 16 x) (le 2 y)) (fold_wide x y d) Bytes))
```

## Describe a program

A problem names inputs, optional assumptions, optional shared values and the term
to compute.

```
(problem
  (inputs (input Bytes))
  (wires (w (text.clean input)))
  (yield (text.join (text.stamp w) w) Bytes))
```

A wire is computed once and used wherever it is named. A site is a wire or the
yield, with a path of `0` for the function side and `1` for the argument side of
an application: `(w)`, `(yield)`, `(yield 01)`. A step at `(w)` changes the shared
value for every use. A step at a use, such as `(yield 1)`, changes that use alone.

## How discovery works

Every transformation is data. When a package is adopted, the engine writes down
the **roles** it plays: which term each side of a rewrite, each fact and each
implementation is about. The **index** lists, for each class of terms, the roles
that class takes part in.

1. The program is scanned once. Each site looks its class up and tries the roles
   listed there, and no others.
2. What fits is kept on the **board**, a tree with the shape of the program.
3. A step replaces terms. The board keeps every site whose term did not change,
   and scans the new nodes and the ones above them.
4. A package that arrives later adds its own matches to the board that is there.

Three theorems say that this loses nothing. `find_is_every`: looking a term up
in its class finds exactly what trying every role finds. `refresh_is_scan`: the
board after any change is the board of a fresh scan. `grow_is_scan`: the board
after adopting packages is the board of the larger library. Rattle proves that
the running functions compute what these theorems are about.

## Keep a program open

```sh
./evolve session -p framework/scenarios/tuning/problem
```

A session reads forms from standard input and answers each as it arrives. A
program, an agent or a person can hold it open.

| Form | Does |
| --- | --- |
| `(do STEP...)` | Takes steps, and says how many sites each one scanned. |
| `(undo N)` | Takes back the last steps. |
| `(instead K STEP...)` | Replaces step `K`, or drops it, and replays the rest. Steps that no longer hold are reported as lost. |
| `(mark NAME)`, `(back NAME)` | Keeps a branch and returns to it. |
| `(assume ATOM)`, `(withdraw ATOM)` | Changes what the caller promises. Steps that relied on it are lost. |
| `(package ...)` | Adopts a package into the open program. |
| `(ask QUESTION)` | Asks. |

## Ask

| Question | Answer |
| --- | --- |
| `offers [SITE]` | Every rewrite, fact and implementation that fits, with what it binds, what it leaves open and what each premise needs. |
| `changes` | The offers that the last step lost and gained. |
| `enable SITE RULE INDEX WAY` | What stands between a transformation and this site: for each premise, the statements that would give it, and the restriction that would, with how many of the remaining choices it keeps. |
| `sufficient ATOM` | Each statement that gives this fact, what it would set the open parameters to, and what it needs in turn. |
| `domain [ATOM...]` | The joint values that the open parameters may still take, and how many also satisfy the atoms. |
| `class SITE` | The equal forms of a term and which of them can run. |
| `general` | For each step taken, the wider families that contain its result, and the parameters at which they do. |
| `apart STEP STEP...` | Which of these steps compete. |
| `uses NAME` | Every statement and implementation that a name takes part in. |
| `state`, `sites`, `check`, `plan`, `history` | The program, its sites, the premises relied on, what would run, the steps so far. |
| `audit` | Whether the board and the verdicts agree with starting over. |

A premise is `proved`, `refuted`, `unproved` or `waiting`. `unproved` means that no
derivation was found within the depth of the request, so a later contribution may
prove it. `waiting` means that it depends on a parameter nobody has chosen.

An answer that may be incomplete says so: `domain` names the statements that could
give more values, `class` says whether it is exhausted, and `offers` lists apart the
equations that fit everywhere.

## Select

```
(do (rewrite (yield) blocks.tune 0 forth (x bx) (y by)))
(ask enable (yield) blocks.widen 0 forth)
(do (restrict (le 16 bx)))
(do (rewrite (yield) blocks.widen 0 forth))
(do (bind bx 16) (bind by 2))
```

| Step | Does |
| --- | --- |
| `(rewrite SITE RULE INDEX forth\|back (BINDER TERM)...)` | Rewrites the site by conclusion `INDEX` of `RULE`. A new name as a binder's value makes it a parameter. |
| `(bind PARAMETER TERM)` | Gives a parameter its value. |
| `(restrict ATOM)` | Adds a condition on the parameters. |
| `(pick SITE IMPL)` | Chooses the implementation for a site. |
| `(share NAME SITE)` | Names the value at a site, so that every equal term uses it and it is computed once. |
| `(slice STEP...)` | Takes steps together, and refuses them if any two give different programs in different orders. |

After the first step above, `domain` lists the six pairs that satisfy `Size`,
`Lanes` and the product together. `enable` says that `(le 16 bx)` keeps three of
them, `(le 2 by)` three, and both together one. A restriction narrows the choice
and nothing else: it proves no premise about the inputs.

A rewrite of several terms into several others is a statement with several `same`
conclusions, taken as a slice. In `framework/scenarios/joint` two passes over
the same input become one pass whose result both use.

## Ask for a property instead of a term

A program can be asked for by what it has to satisfy. The value is a parameter,
and the caller's obligation is a condition on it:

```
(problem
  (inputs (input Bytes))
  (params (r Bytes))
  (require (text_facts.Tight r))
  (yield r Bytes)
  (ensure (text_facts.Tight result)))
```

`sufficient (text_facts.Tight r)` lists every way the library knows to meet it,
whoever contributed it. Any of them can take the place of another, though they
compute different things.

## Go on from an earlier search

```sh
./evolve pin -p PROBLEM -l LOG SAVED
./evolve recall SAVED
```

`recall` replays the exact selection, says whether anything under it changed, and
asks `general`. When a fixed implementation has since become one point of a
family, `general` gives the rewrite into the family and the bindings that give
back the old choice. `(instead K ...)` puts them in its place. Dropping one
binding then opens that parameter and keeps every other decision. `identity` and
`locate` turn a declaration into a hash and back.

## Realize and run

`plan` needs no search. For each site it takes the first implementation that the
package owning the term declares and whose premises are proved, and unfolds by
that package's first defining rewrite when it has none. The order is the owning
package's own, so adding a package never reorders it. Picks and rewrites replace
the default site by site. When no default exists, `plan` names the site and the
term that nothing computes.

`evolve realize -p PROBLEM [-l LOG] NAME OUT` writes the selected program as a
Rattle function with its proof, has Rattle verify it, and keeps in `OUT` the
problem, the steps, the plan, the library entries, the source of every crate that
was proved, the order to build them in, and a record of their hashes. A problem from
bytes to bytes also becomes the executable `OUT/NAME.run`, which reads standard
input and writes standard output. `evolve run OUT NAME` checks the record and
starts it.

## Operate

| Command | Does |
| --- | --- |
| `rebuild OUT DEST` | Proves and builds a realized program again from the sources it carries, without the library or a network. |
| `activate OUT NAME SLOT` | Makes a realized program the live one of a slot. A program that is already running keeps its own executable. |
| `rollback SLOT`, `live SLOT` | Return to the program before, and run the live one. |

## Improve EVOLVE through the library

The engine's own discovery is a term of the library. `evolve.find` means what the
specification in `framework/engine/specs` says, and `evolve.find_opens` takes it
apart into the lookup of a class and the trying of its roles, each of which can
be implemented by itself.

`library/finder_in_place` is a contributed implementation of `evolve.find`. It is
proved to give the same matches, and `./evolve faster finder_in_place` measures it
against the default on the objective in `framework/objectives/find`.

```sh
S=framework/scenarios/self
./evolve realize -p $S/problem -l $S/in_place.log chosen FOUND
./evolve adopt FOUND
```

The engine is then built around it. `./evolve adopt none` returns to the default.
Admission always runs the default engine of the protected checkout, so a
contribution never judges itself.

## Contribute

[Contributing](CONTRIBUTING.md) explains how to write a package and what the
machine admits without review. [Admission](docs/admission.md) explains how to
operate that lane and how another project can adopt it.

## Know what is proved

[What EVOLVE proves](docs/trust.md) lists what Rattle checks, what is assumed,
what the engine does not do yet and what has never been exercised.

## Find your way

| Path | Holds |
| --- | --- |
| `evolve` | The command. |
| `library/` | The packages. Contributions add to it. |
| `framework/engine` | Terms, matching, the index, the solver, selection, lowering and novelty, as the Rattle crate `evolve`, with the laws of the index. |
| `framework/board` | The matches of a program, how they follow a change, and the laws of that. |
| `framework/shell` | The session, the language of its forms and replies, and the Rattle and AnTT that realization writes. |
| `framework/objectives` | What a claim of speed is measured on. |
| `framework/chosen` | The finder that the engine is built with by default. |
| `framework/filter` | Reading standard input and writing standard output, from Rattle's examples. |
| `framework/main`, `framework/witness` | The engine's program, and the program that admission links a package with. |
| `framework/toolchain` | The pinned Rattle release and the steps that build a crate with it. |
| `framework/admission` | What decides a pull request. |
| `framework/scenarios` | Problems, selections and the answers they have to get. |

EVOLVE is under the [Apache License 2.0](LICENSE.md). [NOTICE](NOTICE.md) lists
what it includes from others.
