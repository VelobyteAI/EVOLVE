# Contribute to the library

A contribution is one new package under `library/<name>/`. It adds mathematical
vocabulary, proved knowledge, implementations, or any mix of the three. Nobody
edits the framework to make room for it: the engine reads every package entry and
offers the new work wherever it applies.

```
library/<name>/
  package.evolve      what the package declares
  specs/Lib.antt      the AnTT definitions and proofs the entry names
  src/lib.rt          the Rattle implementations the entry names (omit if there are none)
  proofs/             the proofs of those implementations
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
names are `Type`, `Prop`, `Nat`, `Bytes`, `fn`, `same`, `le`, `lt`, `add`, `mul`,
`sub`, `div` and `mod`. `(fn A B)` is the sort of functions, `(same a b)` is
equality, and a conclusion `(same L R)` makes the fact a rewrite that can be
applied in either direction at any site that `L` or `R` fits.

A binder that no site determines is a parameter. Whoever applies the fact
chooses it later, alone or jointly with other parameters, within what the
premises allow.

An implementation takes each binder by shared reference, in order, and returns an
owned value. `Nat` is `u64`, `Bytes` is `Vec<u8>`, and a sort `package.Name`
is the Rattle type `package::Name`, which has to derive `Drop`. Write the
contract in the declared form, so that the generated wrapper proves without help:

```rattle
pub fn squeeze_fold_pass(x: &Vec<u8>) -> Vec<u8>
    ensures { result ≡ specs.squeeze_fold x.now }
```

Print the canonical form of an entry with `./evolve format <name>`. Admission
compares the file with it byte for byte, so a declaration the engine reads
differently from what you wrote cannot be admitted.

## Verify

```sh
./evolve admit <name>
```

This builds your package and the packages it uses, generates the binding crate
that states each declaration in AnTT and wraps each implementation, and has
Rattle prove both. It then reports what the package adds.

```
(admit text_fused
  (uses text)
  (mean squeeze_fold new)
  (know fuse new)
  (impl squeeze_fold_pass new)
  (verdict eligible))
```

- `known` marks a `know` that already follows from the library within the
  derivation depth. Restating, renaming or specializing a known fact adds nothing.
- `covered` marks an `impl` whose term an existing implementation already
  computes under premises that yours imply. A second implementation is a claim
  of improvement, and that claim is the repository owner's to judge.
- `eligible` means every declaration is new. Any `known` or `covered` gives
  `review`.

## What a pull request may contain

A pull request that only adds new packages, with only `package.evolve`,
`src/**.rt`, `specs/**.antt`, `proofs/**.antt` and `lemmas/**.antt` as plain
files, is checked and merged by machine when admission says `eligible` for each
package within ten minutes. `./evolve lane BASE HEAD` tells you which way a
change goes before you open it.

Everything else waits for a maintainer: a change to an existing package, to
`framework/`, to the workflows or to this file, a package that is `known` or
`covered`, and a pull request that mixes the two kinds. A failed check blocks the
machine path and never widens it.

Source files carry no comments. Rattle proofs use no axioms, no foreign code and
no IO, and the build refuses a package that needs any of them.

Contributions are under the [Apache License 2.0](LICENSE.md). There is no
contributor agreement and nothing is uploaded.
