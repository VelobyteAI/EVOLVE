# Prove packages with Lean

A project can have its packages proved by [Lean](https://lean-lang.org) instead of Rattle. The library stays the same: it lists what
fits a term, says what is missing, puts facts together and merges what is proved. Only who proves is different.

**What there is today:** definitions and theorems. A program that runs is still realized from packages of Rattle alone, and so are
[recasts](guide.md#what-the-library-holds). A project has one prover, and packages of one prover cannot use those of
another: a fact that is proved in Lean says nothing to Rattle.

A new Lean project takes part in the shared library on evocompiler.com, as one of Rattle does: **`init` writes the files that share your
packages publicly under Apache-2.0**, and [the terms](terms.md) say what is sent and how to keep the project private. `fetch` and `find` offer
a Lean project only packages that Lean proved. The shared library takes packages of projects without a `lake` or `base` line in
`evolve.host`, since others do not have what those rest on, and refuses the rest with that reason. If you add such a line, delete
`.github/workflows/graphide.yml` and `SHARE`: they would only send your repository to a check that it cannot pass. Pull requests are still
proved and merged in your own repository. A project that began before Lean packages were shared stays as it is until you run
`evolve graphide` and add `SHARE` yourself.

## Start

```
evolve/evolve init library --prover lean
evolve/evolve toolchain ~/.local/share/evolve/toolchain VelobyteAI/EVOLVE
evolve/evolve toolchain ~/.local/share/evolve/lean
```

This writes `prover lean` into `evolve.host`. The first toolchain is Rattle: the library itself is a program that Rattle proved, and
is built with it. The second is Lean 4.37.1, about 3.3 GB. `EVOLVE_LEAN_DIR` names another place for it, and
`EVOLVE_LEAN_ARCHIVE` another address or a file to take its archive from, which has to be the same archive. Everything else is as on
[the start page](start.md).

## Write a package

A package is one directory with one file of plain Lean:

```lean
import Evolve.words
namespace word_facts

def Low (x : List Nat) : Prop := words.fold x = x

theorem low_fold (x : List Nat) (h : Low x) : words.fold x = x := h

end word_facts
```

- The file is `library/word_facts/Lib.lean`, and every name in it starts with the name of the package.
- It imports the packages that it uses, as `Evolve.NAME`, and nothing else.
- It uses no `sorry` and no axioms but `propext`, `Classical.choice` and `Quot.sound`.

Then have the package declared and proved:

```
evolve/evolve declare word_facts
evolve/evolve admit word_facts
```

**You do not list your theorems by hand.** `declare` reads the compiled file and writes `package.evolve`, with every definition, type,
inductive predicate and theorem that has a name of its own and a statement that the library can speak about. It says which ones it
left out. Run it again after a change. `admit` refuses an entry whose statement is not the one that Lean finds.

A statement can speak about `Nat`, `List Nat`, `Prop`, functions, your own types and definitions, your [short names](#give-imported-things-a-short-name) for imported things, and with `=`, `<`, `≤`, `¬`, `+`, `-`, `*`,
`/` and `%`. A conclusion can be a conjunction. What stands outside of that, such as `∃`, a `fun` or a generic list, needs a definition
that gives it a name.

## Use the Lean and the Mathlib that your project has

If your repository is a Lake project, or has one in a directory, name it in `evolve.host`:

```
lake .
```

Then `lean-toolchain` says which Lean is used and `lake-manifest.json` which dependencies, in place of the version above. Both count into what
a proof rests on, so a change of either has everything proved again. A package can import what the manifest pins, such as Mathlib. Of the
project's own modules it can import only [those that you name](#build-on-the-modules-that-you-have). The sandbox sees the
directory of the Lake project and nothing beside it, so its `.lake/packages` has to hold the packages themselves and not links to another place. Build the project first, or let `evolve toolchain DEST` fetch that Lean
and build what the packages import. EVOLVE's tests use Lean 4.37.1, and 4.35.0 was tried by hand. What is imported is trusted
as it was built. Compiling a file loads its imports each time, as Lean always does. Judging loads them once for all packages of one `admit`.

### Build on the modules that you have

Your lemmas do not have to become packages first. Name the modules that packages may build on, one to a line:

```
base MyLib.Stable
```

Packages can then import these modules and what they import inside your project, and nothing else of it. Before the first package,
Lean's kernel checks that whole base again, once, on top of its dependencies as they were built. The content of its compiled modules counts into
what every package here rests on. So if one of them changes, the base and all packages are checked again, while the rest of your project can
change freely. Keep the base to what is settled. Packages that rest on a base are for this project alone.

### Give imported things a short name

 The library only knows what a package declares, so this goes for your base as well. An `abbrev` without parameters is such a name:

```lean
abbrev Square := Fin 64
abbrev Squares := Finset Square
abbrev size := @Finset.card Square
```

`declare` then writes `Square` wherever a statement says `Fin 64`, and `(size s)` where it says `s.card`. A package that others import can hold
the names for all of them. For a theorem that it leaves out, `declare` says which things have no name yet.

## Ask

A theorem that ends in an equation is a rewrite, and any other is a fact that premises can rest on:

```
evolve/evolve ask -p PROBLEM offers
```

With a problem that yields `(words.fold (words.fold x))` this offers `word_facts.low_fold`, since `fold_low` proves what it needs.

## What is checked

`admit` compiles the file, has the result written out as plain text, and then asks Lean's kernel three things, by a program of EVOLVE that
reads nothing but that text, the texts of the packages below and `package.evolve`:

1. Every definition and proof is checked again from the beginning, on top of what it imports.
2. Each entry has exactly the statement that `package.evolve` gives it. The statement is built from that file and not from the
   package's own notation.
3. No entry rests on an axiom other than the three above.

**A Lean file can run programs while it is compiled.** So that happens in a sandbox without a network, which can write one directory and
is gone before anything is judged. The checker gets fresh copies, and its own sandbox can write nothing. This needs `bubblewrap` and on
Ubuntu [one setting](guide.md#give-ubuntus-bwrap-a-sandbox). Where there is none, nothing is compiled, unless you set `EVOLVE_TRUST_LEAN=1`
because you trust every Lean file in the library. Admission never takes that setting over.

What this leaves to trust: Lean's kernel, the short program that reads the text, what the project imports as it was built, and that a definition
means what you think. No compiled file of a package is read when it is judged.

## Look at a Lean project that you have

This needs no package and no library. In a Lake project that is built already:

```
lake env lean --run evolve/framework/provers/lean/Report.lean MyProject.Module
```

It prints one line of JSON for each declaration that somebody wrote in the project's own modules: its module and line, name, kind and statement,
what it uses in the project (`uses`) and beyond it (`uses_outside`), where a private or generated declaration stands for what it uses itself, and every axiom that it rests on at any depth, `sorryAx` among them. The last
line says how many modules it trusted as they were built, such as those of Mathlib. With `--recheck` Lean's kernel checks the
project's own modules again on top of those. It writes nothing, and says nothing to anybody. Like every import of your project, it runs
what the modules initialize.
