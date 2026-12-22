# Contribute to the library

A contribution is one new package under `library/<name>/`. It adds mathematical
vocabulary, proved knowledge, implementations, or any mix of the three. Nobody
edits the framework to make room for it: the engine reads every package entry and
offers the new work wherever it applies.

```
library/<name>/
  package.evolve      what the package declares
  specs/Lib.antt      the AnTT definitions and proofs that the entry names
  src/lib.rt          the Rattle implementations that the entry names (leave it out if there are none)
  proofs/             the proofs of those implementations
  lemmas/             proofs that other packages may import (optional)
  gains/Lib.antt      the proofs that the package adds what it claims to add
```

## Declare

```
(package text_fused
  (use text)
  (mean squeeze_fold () (fn Bytes Bytes))
  (know fuse ((x Bytes)) () ((same (text.fold (text.squeeze x)) (squeeze_fold x))))
  (impl squeeze_fold_pass ((x Bytes)) () (squeeze_fold x) Bytes))
```

| Declaration | Says | You supply |
| --- | --- | --- |
| `(mean NAME (BINDERS) SORT)` | `NAME` is a mathematical object of that sort. Binders make it a family over sorts or values. | `specs.NAME`, an AnTT definition of that type |
| `(know NAME (BINDERS) (PREMISES) (CONCLUSIONS))` | For every value of the binders, the premises together give every conclusion. | `specs.NAME`, an AnTT proof of exactly that statement |
| `(impl NAME (BINDERS) (PREMISES) TERM SORT)` | The Rattle function `NAME` computes `TERM` whenever the premises hold. | `pub fn NAME` in `src/lib.rt` with that contract |

A term is a name, a number or an application `(f a b)`. Names of other packages
are written `package.name` and need the package in `(use ...)`. The built-in
names are `Type`, `Prop`, `Held`, `Ghost`, `Nat`, `Bytes`, `fn`, `same`, `le`, `lt`, `not`, `add`,
`mul`, `sub`, `div` and `mod`. `(fn A B)` is the sort of functions, `(same a b)` is
equality, and a conclusion `(same L R)` makes the statement a rewrite that can be
applied in either direction at any site that `L` or `R` fits.

A binder that no site determines is a parameter. Whoever applies the statement
chooses it later, alone or jointly with other parameters, within what the
premises allow. A binder's name appears in generated Rattle and AnTT, so it cannot
be a keyword of either.

The proof of a `know` has the type that the entry spells: each binder becomes
`(x : SORT) →`, each premise `P →`, and the conclusions are joined by `×`.

```antt
pub fuse : (x : List ℕ) → fold (squeeze x) ≡ squeeze_fold x
```

An implementation takes each binder by shared reference, in order, and returns an
owned value. `Nat` is `u64`, `Bytes` is `Vec<u8>`, and a sort `package.Name`
is the Rattle type `package::Name`, which has to derive `Drop`. Write the
contract in the declared form, so that the generated wrapper proves without help:

```rattle
pub fn squeeze_fold_pass(x: &Vec<u8>) -> Vec<u8>
    ensures { result ≡ specs.squeeze_fold x.now }
```

**Things with memory.** A sort of sort `Held`, such as `(mean Machine () Held)`, is a Rattle
trait with a ghost `meaning`. Its values keep a state that the declaration does not name,
so two implementations can remember different things and still meet the same contract:

```rattle
pub trait Machine<level l> where l >= 1, logic l {
    ghost meaning: { Self → specs.Machine };

    fn step(&mut self, event: u64) -> u64
        ensures state { meaning self.new ≡ specs.advance (meaning self.old) event }
        ensures answer { result ≡ specs.answer (meaning self.old) event };
}
```

In AnTT the sort is a record that hides the type of its state, so it lives in `Type 1`. An
implementation that makes such a value returns `impl Machine<l> + Drop<l>`, takes every
argument by value, and says `ensures { result-Machine.meaning result ≡ specs.tally }`. An
argument of such a sort is a type parameter bounded by the trait, so one implementation
joins any two machines. A binder of sort `Type` is a type parameter `P: Drop<l>` and is not
passed. `framework/scenarios/held` has all of this in two small packages.

**Things that only statements speak of.** A sort of sort `Ghost`, such as
`(mean Terms () Ghost)`, has no Rattle type. A problem can take such a value as an input,
and then promises what it promises for every one of them. The realized function has it as a
`ghost` argument and nothing is passed when the program runs. The sort lives in `Type 1`,
so it can be a record that holds types and statements. `framework/scenarios/promised` asks for a machine that serves
every model.

A binder of sort `(fn A R)` is a type parameter in that place, bounded by the
trait `call1::Call<A, R>`. A function of five arguments is a `call5::Call`, and so on
for any number. Put `call1` under `use`, call it with `f.call(x)`, and write its meaning in the contract:

```rattle
#[total]
pub fn each_loop<F: call1::Call<Vec<u8>, Vec<u8>>>(f: &F, x: &Rows) -> Rows
    ensures { result ≡ specs.each (F-Call.meaning f.now) x.now }
```

End the declaration with `total` and mark the function `#[total]` if it always ends
without a panic. Programs that promise to end can use no other.

Premises go in one `requires` clause, joined by `×`. An implementation does no
input or output, and declares no function that it does not define.

Print the canonical form of an entry with `./evolve format <name>`. Admission
compares the file with it byte for byte, so a declaration that the engine reads
differently from what you wrote cannot be admitted.

To restructure what others contributed, add the new form and a `recast` for each
entry that follows from it. Nothing is edited or removed. You supply the steps, and
the engine writes the theorem or the function that shows the old entry:

```
(recast NAME ENTRY (CONDITIONS) (BY...) (STEPS)...)
```

## Say what it adds

The burden is yours: a package says what it adds to the library that is there, and
the checker decides whether that is true. A search that finds no earlier derivation
is never taken as a sign that something is new.

| Gain | Claims | You prove in `gains/Lib.antt` |
| --- | --- | --- |
| `(gain NAME beyond KNOW (MEANS))` | No derivation from the statements that are there gives this one, however long. It has one conclusion, uses each of its binders, speaks only in words the library had before, and does not give the value of a named meaning at one point. | For each premise, that the statement is false without it, that the premises can hold, and that they fix no binder to one value. Then another reading of the named meanings under which every earlier statement about them still holds and this one fails. |
| `(gain NAME first IMPL)` | It is the first `impl` of this meaning, which the library had before, that is `total` and has no premises. The term is the meaning with an input for each argument. If the library can compute it through its equations, the `impl` is `covered`. | Nothing. |
| `(gain NAME faster IMPL OBJECTIVE)` | It is faster on that objective, by a tenth or more, than every `impl` of the meaning that can run there. | Nothing. It is measured there, for equal outputs. |
| `(gain NAME covers RECAST)` | A recast serves an old `impl` exactly where the old term and the new one agree, and no recast served that before, of this `impl` or of another for the same term. | That they do not agree everywhere, that where they agree each condition holds, and that not every such setting lies under the conditions of an earlier recast. |
| `(gain NAME distinct MEAN)` | The package's own meaning is not a constant, not one of its arguments and none of the earlier meanings of its sort. | Each of those. |

These proofs settle what a search cannot. If a condition is impossible, only narrows or
restates what was covered, or was never needed, the proof does not exist.

A `recast` without conditions `retires` its entry and needs no claim, since the entry
was still offered.

A machine admits **one package with one entry**: one `know`, one `impl` or one
`recast`, and that entry is the gain. Nothing else can come along unseen. What needs
more goes in steps, each a package of its own, or is left for a person. The kinds that
may decide are listed in `framework/admission/accepts`, and the list is the owner's to
change.

- `beyond`, `first` and `faster` decide. An `impl` that is partial or has premises is
  left for a person unless it is faster, so that it cannot hold the place of a whole
  one.
- `covers` decides if everything under `BY` was in the library before.
- `retires` decides for a `know` whose place is taken by entries that were there. For
  an `impl` it decides if every case ends in one earlier recast of the same entry,
  which is how independent conditional work is joined. Otherwise a person looks, since
  the old one may have been the faster way.
- **A new meaning is left for a person.** Anyone can define a word, and what it hides
  from a machine is unbounded: an old function, an old fact, a second copy of the
  library. `distinct` helps the person. A meaning waits once. As soon as it is in the
  library, whatever is said in it is decided like anything else.

A replacement that goes back to the old entry is `circular`.

`./evolve owes <name>` prints the exact statements. A `know` stands on its own
`beyond`, or on meanings shown `distinct` that each of its conclusions speaks of, or,
if only its premises speak of them, on being used by a recast of the package. An
`impl` stands on computing such a meaning, or on its own `first` or `faster`. If the
library moves before your package is admitted, you may owe more.

```
(package text_parts
  (use text)
  (know clean_splits ((x Bytes)) () ((same (text.clean x) (text.fold (text.squeeze x)))))
  (gain splits beyond clean_splits (text.clean)))
```

Reading `text.clean` as the function that returns nothing keeps every earlier
statement about it and breaks `clean_splits`, so nothing that was there implies it.

## Verify

```sh
./evolve lint
./evolve admit <name>
```

This checks the entry's form, says what the package adds, builds your package on
the packages it uses, generates the binding crate that states each declaration
in AnTT and wraps each implementation, has Rattle prove both, and has Rattle
reach a verdict on a program linked with all of them.

```
(admit text_parts
  (know clean_splits new)
  (verdict eligible))
(admit text_fused
  (mean squeeze_fold new)
  (know fuse name)
  (impl squeeze_fold_pass covered)
  (verdict measure))
```

- `known` marks a `know` that the library already gives: the engine derives it
  from what is there, or it is an equation whose two sides the library's rewrites
  already join. Restating, flipping, specializing or chaining known statements
  adds nothing.
- `name` marks an equation that only gives a name of the package to something. It
  adds nothing by itself, and everything else in the package is judged with the
  name taken away.
- `vacuous` marks a declaration whose conditions on numbers no value was found to
  meet. The search is small, so a person may know better.
- `unshown` marks a `recast` whose steps do not get to the old entry, with the
  reason. `circular` marks one that rests on the entry itself, or whose admission would
  undo a recast that is there. A recast that shows no more than another is `known`.
- `covered` marks an `impl` of something the library can already compute: its
  term, or a form of it that the library's rewrites reach. A second way to compute
  a term is a claim of improvement, and has to show it. `squeeze_fold_pass` is
  covered because `fuse` says that its term is `text.fold (text.squeeze x)`, which
  `text` already computes.
- `unclaimed` marks a `know` or `impl` that no gain grounds. A gain whose claim is
  false on its face is `refused`, and `(owes N)` counts the proofs that the others need.
- `eligible` means that every `know`, `impl` and `recast` is new and that there is at
  least one, and `(decided by KIND...)` names an accepted gain. The proofs of the gains
  have to hold as well. `measure` means that some `impl` claims to be faster and nothing else stands against
  it. Anything
  else is `review`.

`./evolve faster <name>` settles `measure`. Each `impl` that claims it is realized in
the place of every other one, for each objective under `framework/objectives` that its
term fits. The sides take turns for five rounds, in an order that changes. It passes if
the outputs are the same, its slowest run on the objective it named beats the fastest
of every other by a tenth, and it is not slower in the same sense anywhere else. Objectives belong to
the framework. If none fits, open an issue or a reviewed change that adds one.

A package is judged against the packages that do not use it, and packages that are
proposed together are judged together. Two packages in turn can give a term a second
implementation: one computes a meaning nobody knew, and a later one proves it equal
to a known one. That is new knowledge, and the default stays what it was.

## What a pull request may contain

A pull request that only adds new packages, with only `package.evolve`,
`src/lib.rt`, `specs/**.antt`, `proofs/**.antt`, `lemmas/**.antt` and `gains/**.antt` as plain
files, is verified and merged by machine when each package is `eligible`, or is
`measure` and shows its gain, within ten minutes. A package whose Rattle code spans several files waits for review. `./evolve lane BASE HEAD` tells you which way a change goes before
you open it.

Everything else waits for a maintainer: a change to an existing package, to
`framework/`, to the workflows or to this file, a package that is `known`, one that
is `covered` without a measured gain, and a pull request that mixes the two kinds. A failed check blocks the
machine path and never widens it.

Source files carry no comments.

Contributions are under the [Apache License 2.0](LICENSE.md). There is no
contributor agreement and nothing is uploaded.
