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

## Ask

| Question | Answer |
| --- | --- |
| `sites` | Every site and the term at it. |
| `offers [SITE]` | Every rewrite, fact and implementation that fits a site, with what it binds, what it leaves open and what each premise needs. |
| `sufficient ATOM` | Each statement that would give this fact, and what it needs in turn. |
| `check` | The premises that the steps so far rely on. |
| `domain` | The joint values that the open parameters may still take. |
| `plan` | The implementations that would run now, in order. |
| `state` | The program after the steps. |

A premise is `proved`, `refuted`, `unproved` or `waiting`. `unproved` means that no
derivation was found within the depth of the request, so a later contribution may
prove it. `waiting` means that it depends on a parameter nobody has chosen. An
offer is `ready` when it can be taken now, `blocked` when a premise is refuted,
`unproved` or `waiting` otherwise.

## Select

A selection is a list of steps. The engine replays the whole list on every
request and keeps nothing between requests, so undoing a step means sending the
list without it, and two branches are two lists.

```
(log
  (rewrite (yield) blocks.tune 0 forth (x bx) (y by))
  (restrict (le 16 bx))
  (rewrite (yield) blocks.widen 0 forth)
  (bind bx 16)
  (bind by 2)
  (pick (yield) blocks.fold_wide_loop))
```

| Step | Does |
| --- | --- |
| `(rewrite SITE RULE INDEX forth\|back (BINDER TERM)...)` | Rewrites the site by conclusion `INDEX` of `RULE`. A new name as a binder's value makes it a parameter. |
| `(bind PARAMETER TERM)` | Gives a parameter its value. |
| `(restrict ATOM)` | Adds a condition on the parameters. |
| `(pick SITE IMPL)` | Chooses the implementation for a site. |

A step is refused when a premise it needs is refuted or cannot be proved, and the
refusal says which. After the first step above, `domain` lists the six pairs that
satisfy `Size`, `Lanes` and the product together. The restriction leaves three, and
`widen` leaves `(16, 2)`. Binding `bx` to 8 before `widen` gets
`(refused 3 (refuted (le 16 8)))`.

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

## Search from outside

`./evolve build` prints the path of the engine. The engine is a filter: it reads
the library's entries, a problem, a list of steps and one question, and writes the
answer. A searcher can call it directly, as often as it likes, on as many
branches as it likes. [The protocol](docs/protocol.md) describes every form.

## Improve the engine through the library

The engine's own discovery is a term of the library, `evolve.find`, whose meaning
is the specification in `framework/engine/specs`. `library/finder_idle` is a
contributed implementation of it. Realizing `evolve.find` with a pick builds a
proved finder, and `EVOLVE_FINDER=OUT EVOLVE_HOME=elsewhere ./evolve build`
builds an engine around it. Admission always runs the engine of the protected
checkout, so a contribution never judges itself.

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
| `framework/engine` | Terms, matching, the solver, discovery, selection, lowering and novelty, as the Rattle crate `evolve`. |
| `framework/shell` | The request language, the replies and the Rattle and AnTT that realization writes. |
| `framework/chosen` | The finder that the engine is built with by default. |
| `framework/filter` | Reading standard input and writing standard output, from Rattle's examples. |
| `framework/main`, `framework/witness` | The engine's program, and the program that admission links a package with. |
| `framework/toolchain` | The pinned Rattle release and the steps that build a crate with it. |
| `framework/admission` | What decides a pull request. |
| `framework/scenarios` | Problems, selections and the answers they have to get. |

EVOLVE is under the [Apache License 2.0](LICENSE.md). [NOTICE](NOTICE.md) lists
what it includes from others.
