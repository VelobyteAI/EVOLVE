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
as it was built. Reading a file loads its imports each time, as Lean always does. Judging loads them once for each different set of modules that the packages of one `admit` import, one set after another.
The programs that read and judge are compiled once for each Lean, into `EVOLVE_HOME`.

### Build on the modules that you have

Your lemmas do not have to become packages first. Name the modules that packages may build on, one to a line:

```
base MyLib.Stable
```

Packages can then import these modules and what they import inside your project, and nothing else of it. Before the first package,
Lean's kernel checks that whole base again, once, on top of its dependencies as they were built. One process checks all modules that can stand beside each other.
A module that shares a name with another, and each one above it, gets a process of its own, one after the other. The base counts only if the answers name every module exactly once, and if none of its files changed meanwhile. It also compiles each of them again,
and stops if a module was not compiled from the text that is there. If one of its modules changes, the whole base is checked again, and the
packages that reach that module are proved again: those that import it, or import something that rests on it, and those that use such a package. The rest of your project can change freely.
So a module that no package imports yet can join the base without any package being proved again, unless its name begins with a word that no module of the base began with so far. Then all are, since Lean looks up a module by that first word.
Write each import of a `Lib.lean` in a line of its own: a package whose compiled file imports something that no such line names is refused. Packages that rest on a base are for this project alone.

### What a proof is tied to

A package counts as proved only while all of this is as it was: its two files and those of the packages it uses, the compiled files
of the base modules that it reaches, whether `evolve.host` names them, the first words of the names of all base modules, the line `definitions`, `lean-toolchain`, `lake-manifest.json`, the text that was judged, and the programs here that judge. Two things are taken on trust:

- **Lean and the dependencies, such as Mathlib,** count by the versions that the project pins. If their files are changed in place, nothing notices.
- **`EVOLVE_HOME`** holds the verdicts. Whoever can write there can write a verdict, so give it to nobody whom you would not let judge.

Verdicts are kept as they come. An `admit` of many packages has those that it compiled so far judged every 300 seconds, or as many as `EVOLVE_STAMP_AFTER` says, and what was proved by then stays proved if it stops later.
Each time takes one more judge, which loads the imports again.

### Give imported things a short name

 The library only knows what a package declares, so this goes for your base as well. An `abbrev` without parameters is such a name:

```lean
abbrev Square := Fin 64
abbrev Squares := Finset Square
abbrev size := @Finset.card Square
```

`declare` then writes `Square` wherever a statement says `Fin 64`, and `(size s)` where it says `s.card`. A package that others import can hold
the names for all of them. For a theorem that it leaves out, `declare` says which things have no name yet.

### What is done again when EVOLVE changes

The files in `framework/provers/lean` say what rests on them:

- `base.sh`, `Base.lean` and `Closure.lean` stand under everything. A change has the base checked and every package judged again.
- `rules.sh`, `Judge.lean` and `Lend.c` stand under every verdict. A change has every package judged again, from the text that was kept, and no proof is run again.
- `Plain.lean`, `Values.lean`, `Elaborate.lean` and `Export.lean` read packages. A change has the packages with definitions read again. A theorem's proof is only a proposal to the judge,
  so it is run again only if a package below it now reads differently.
- `prover.sh` asks and words the answers. Nothing rests on it: `rules.sh` runs as a process of its own, reads the settings itself and writes the verdicts. It can be asked for the
  wrong thing, and then the answer is a refusal, or a verdict on other files than the library holds, which does not count.

Whoever can write to `EVOLVE_HOME` can still write a verdict, as said above.

### Limit what a lemma may take

```
lemma 2000
```

in `evolve.host` limits each theorem and lemma to about so many milliseconds of tactics and kernel together. Loading Lean does not count, and neither does a definition,
unless it proves something or uses tactics.

- It is measured in Lean's own count of work, 8,000,000 to a second, so a busy machine gives the same answer. One second of processor time can be 6 to 15 million, depending on
  the proof. A lemma is also stopped once it has taken the limit in processor time, or five times that while other programs share the
  processors, since the same work then takes longer. One that waits and does nothing for 10 seconds is stopped too.
- A text that sets `maxHeartbeats`, `Elab.async`, or an option whose name begins with `debug.` or `internal.` is refused, since those lift the limit or hide errors. Any other option may be set.
- A proof beyond the limit is refused even if it is right. Cut it into lemmas, or prove a general lemma, often by induction on the size.
- `admit` then prints one line for each lemma, `(said PACKAGE) {...}`, with `tactics_ms`, `kernel_ms`, and how much of the limit it used, `used_percent`. A refused one has `refused`: `limit`, `wrong` if Lean decided it false,
  `unfinished`, or `error`. It says what was `known` and what is `left` to prove. Lean goes on after a lemma or a `have` that fails, so one run shows all of them.
- The proofs of theorems are worked on side by side: what follows a theorem only uses what it states. Where two of them leave different helper theorems under one name, all is done once more in order.
- More than a megabyte of such lines is cut off, and `admit` says so. What a proof prints itself comes on standard error, at most a megabyte of it, and none of its lines begins with a bracket.
- A `remark` is no refusal: a long proof without a `have`, or a proof by cases of numbers.

The limit guides whoever writes a proof, and holds nothing that means harm. A text that runs programs of its own can write false lines about its steps, and can leave work to a program that it does not wait for.
Neither makes a false claim count, since the judge reads none of it. What protects the machine is a limit of time and memory around the whole of `evolve admit`, which whoever starts it has to set.

The limit counts into no proof, so a change of it has nothing proved again.

## Ask

A theorem that ends in an equation is a rewrite, and any other is a fact that premises can rest on:

```
evolve/evolve ask -p PROBLEM offers
```

With a problem that yields `(words.fold (words.fold x))` this offers `word_facts.low_fold`, since `fold_low` proves what it needs.

### Keep provers loaded

Most of what a small package takes is loading its imports, once to compile it and once to judge it. The first can be spared; a verdict always comes from a judge that was started for it. `evolve lend DIR MOST FREE_BYTES IDLE_MS` keeps processes that have loaded them, and lends a copy of one to each package.
Every `evolve admit NAME` with `EVOLVE_WAITING=DIR` then uses them, in this home or in one that `beside` made from it, and as many at once as you like. `DIR` must not exist.
`evolve lend` goes on until its standard input ends. Then everything that it started ends too.

A copy counts to the process that lends and not to the `admit` that asked. So put the limit of time and memory around `evolve lend` too, if packages come from hands that you don't know: without one, a proof in a copy can take all the memory and processors there are.

- The first package that rests on a set of modules and packages has it loaded, and all that rest on the same get copies. At most `MOST` processes stay. Another one takes the place of the one that nobody asked for longest, unless that was asked
  within 10 seconds. None starts while less than `FREE_BYTES` of memory are free, and one that nobody asked for `IDLE_MS` ends; 0 means never.
- Copies compile packages and read definitions, and decide nothing. If there is none, or it ends without an answer, `admit` does what it does without them. Whether the compiled file holds what its text says is compared by a new process, and a new
  judge checks that text.
- A copy is made by `fork`, so nothing that it does reaches the process that it came from or another copy. It has processes, files and a network of its own, and all of it ends with the answer, or when the one who asked is gone.
- What was loaded has to be what the package needs: the imports, the compiled files and texts of the packages it uses by content, and the base, the programs of this prover and everything else that a verdict is tied to by their names here.
  Before each copy the process looks at every compiled module that it loaded: its device, inode, size and both times of change, in nanoseconds. If one changed, the process ends. Only root, or a clock that is set back, could hide a change.

## What is checked

`admit` compiles the file, has the result written out as plain text, and then asks Lean's kernel three things, by a program of EVOLVE that
reads nothing but that text, the texts of the packages below and `package.evolve`:

1. Every definition and proof is checked again from the beginning, on top of what it imports.
2. Each entry has exactly the statement that `package.evolve` gives it. The statement is built from that file and not from the
   package's own notation.
3. No entry rests on an axiom other than the three above.

A package is judged with the modules that it and the packages below it import, and with nothing else that happens to be judged beside it.

### Allow plain definitions only

What a definition means depends on what stands before it in its file: an `instance`, an `open` or a second definition can change how
the next one is read. If your packages come from many hands and a definition has to mean what its own text says, add this line to `evolve.host`:

```
definitions plain
```

A package that defines anything then holds one `def` for each `mean` of its `package.evolve`, in the same order and with the same parameters, and no
theorem. The file has one layout: the imports, an empty line, `noncomputable section`, `namespace NAME`, the definitions with one to a line, and `end NAME`, with an
empty line between these parts. EVOLVE writes that layout from what the parser found and compares, so a comment or a second definition in a line is refused. Lean's own parser reads the file before any of it is compiled, and refuses every other command, `by` and other terms that
run code, a name that would hide an imported one, and an import that is neither a `base` module nor Lean's own beginning. A `base` module that brings an instance, a notation, a macro or another name by `export` is refused there too, unless it is `local`.
That first process also says what each definition means, by its text alone and without compiling anything. Another one compiles the file. The judge compares the two term by term, so
neither of them can give a name another value alone. Theorems
go into packages of their own, which may hold any helpers they need: a statement is built from `package.evolve`, so nothing in that file can change what it says.
Names that nothing binds are errors in every package. The line counts into every proof, so adding it has all packages proved again.

**A Lean file can run programs while it is compiled.** So that happens in a sandbox without a network. It sees Lean, what the project
imports, and the files of this one package and those below it, and can write to none of them. The compiled file and its text come out through a pipe, and
what it may give out is limited. All its processes end with it, before anything is judged. The checker gets fresh copies and can write nothing either. Verdicts
are written outside of any sandbox, by `evolve` itself. This needs `bubblewrap` and on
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
