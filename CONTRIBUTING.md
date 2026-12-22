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
names are `Type`, `Prop`, `Nat`, `Bytes`, `fn`, `same`, `le`, `lt`, `not`, `add`,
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
| `(gain NAME beyond KNOW (MEANS))` | No derivation from the statements that are there gives this one, however long. It has one conclusion and speaks only in words the library had before. | That its premises can hold, if it has any, and another reading of the named meanings under which every earlier statement about them still holds and this one fails. |
| `(gain NAME first IMPL)` | Nothing computed this meaning, which the library had before. The term is the meaning with an input for each argument. | Nothing, without premises. With them, that they can hold where no earlier conditional `impl` served. They speak neither of the meaning nor of the package's own. |
| `(gain NAME faster IMPL OBJECTIVE)` | It is faster on that objective. | Nothing. It is measured there, for equal outputs. |
| `(gain NAME covers RECAST)` | A recast with conditions serves settings of the old entry that no recast served before. | That not every setting under its conditions lies under those of an earlier recast of that entry. |
| `(gain NAME distinct MEAN)` | The package's own meaning is not a constant, not one of its arguments and none of the earlier meanings of its sort. | Each of those. |

The `covers` proof settles what a search cannot. If the conditions are impossible, or
only narrow or restate what was covered, every such setting is already served and the
proof does not exist.

A `recast` without conditions `retires` its entry and needs no claim, since the entry
was still offered. A recast with conditions needs `covers`, unless another recast of
the package rests on it.

A recast decides an admission only if it brings nothing that could be the old entry
under a new name. That is so in three cases:

- Everything under `BY` was in the library before.
- Every case ends in one earlier recast of the same entry. This is how independent
  conditional work is joined, and the package may bring what tells the cases apart.
- The package takes away more conclusions than there are in all of its own entries
  under `BY`, where an `impl` counts as one.

A `covers` claim decides only in the first case, and with conditions in words that
the library had. A condition that the steps do not need is refused. So is a
replacement that goes back to the old entry, as `circular`. An `impl` that is
replaced by more than one call is left for a person, since it may have been the
faster way.

Every meaning that the package brings has to be shown `distinct`, or be named by one of
its equations, and be spoken of.

New vocabulary is not yet a gain. Anyone can define a word, and `distinct` cannot
rule out that it is an old one in disguise. So `distinct` supports what the package
says in its own words, and something else has to decide: a package is `eligible` only
if at least one of its gains is of a kind listed in `framework/admission/accepts`,
which are `beyond`, `first`, `faster`, `retires` and `covers`. A package that brings
only new vocabulary goes to a person. The list is the owner's to change.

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
- `merges` marks an entry that would be `known` or `covered`, in a package that uses
  such entries to recast a larger number of entries of other packages, so that the
  library ends with fewer independent choices. It counts as new.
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
the place of the one in use for every objective under `framework/objectives` that
its term fits, and each side runs five times in turn. It passes if the outputs are
the same, its slowest run is faster than the fastest of the one in use on the
objective it named, and it is not slower in the same sense on any other. Objectives belong to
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
