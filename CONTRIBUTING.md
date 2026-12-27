# Contribute to the library

A contribution is one new package under `library/<name>/`, or a few that belong together. It adds mathematical
vocabulary, proved knowledge, implementations, or any mix of the three. Nobody
edits the framework to make room for it: the engine reads every package entry and
offers the new work wherever it applies.

**What you contribute here is shared publicly under the [Apache License 2.0](LICENSE.md)**, with every project that takes from the
library on evocompiler.com, as soon as Graphide passes your pull request, also if it is never merged.
[The terms](docs/terms.md) say what is sent.

```
library/<name>/
  package.evolve      what the package declares
  specs/Lib.antt      the AnTT definitions and proofs that the entry names
  src/lib.rt          the Rattle implementations that the entry names (leave it out if there are none),
                      with its modules beside it if it has any
  proofs/             the proofs of those implementations
  lemmas/             proofs that other packages may import (optional)
  case/log            a selection that shows what the package is good for
  case/problem        the problem that it builds, unless it is EVOLVE's own engine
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
premises allow. A premise such as `(Limit n)` on a number can be met only by the numbers for which some
statement gives it. **State it for the whole range in which it holds**, with a premise that compares, and not
only at the numbers that you tried: `(know limit_any ((n Nat)) ((le n 65535)) ((Limit n)))`.
[The guide](docs/guide.md#state-a-range-of-numbers) shows how. `admit` says so when a premise is met at single
numbers alone. If it holds for no others, leave it. A binder's name appears in generated Rattle and AnTT, so it cannot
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
joins any two machines. Two parts of one program may both take the same struct by value, so derive `Clone`, beside
`Copy` or `Drop`, for the struct and for what is in it. EVOLVE then writes a copy wherever the value is still needed later, and
proves that it is equal. A binder of sort `Type` is a type parameter `P: Drop<l>` and is not
passed. `framework/scenarios/held` has all of this in two small packages.

An implementation can also use such a value up and return an ordinary one. It then takes only the values with
memory by value and borrows the rest: `fn try_once<level l, M: Machine<l> + Drop<l>>(m: M, input: &Vec<u8>) -> u64`,
with `l >= 1` and `logic l` under `where`. `framework/scenarios/consumed` has one.

**A part that is needed several times.** A thing with memory is given away once. If an
implementation needs any number of them, such as one for each port, let it take a maker: a held sort whose
trait has an associated type and a method that opens another one.

```rattle
pub trait Maker<level l> where l >= 1, logic l {
    type Made: Machine<l> + Drop<l>;

    ghost meaning: { Self → specs.Maker };

    fn make(&self) -> Self::Made
        ensures { Self-Made-Machine.meaning result ≡ specs.made (meaning self.now) };
}
```

Each implementation of `make` is marked `#[total]`, and the type that it makes needs a name.
`framework/scenarios/repeated` opens one maker twice.

**A part that is opened afresh for each of many values.** An implementation can also take the
function that opens the part, and call it as often as it likes. Its sort ends in a held sort, as in
`(make (fn seeds.Pace machine.Machine))`. Whoever chooses a program names such a function by its
body, and EVOLVE writes it. The names in the signature follow the argument:

```rattle
#[total]
pub fn both_open<level l, C: Machine<l> + Drop<l>, F: Fn(Pace) -> C + Drop<l>>(make: F, one: Pace, other: Pace) -> impl Machine<l> + Drop<l>
where
    l >= 1,
    logic l
    ghost make_meant: { specs.Pace → specs.Machine }
    requires given { specs.Ready one × specs.Ready other }
    requires make_able { (pace : specs.Pace) → specs.Ready pace → F-Fn.pre make pace }
    requires make_sound { (pace : specs.Pace) (made : C) → F-Fn.post make pace made → C-Machine.meaning made ≡ make_meant pace }
    ensures { result-Machine.meaning result ≡ specs.both make_meant one other }
```

`given` holds the premises of the `impl`. Two more declarations go with it:

```
(opener both_open make (pace) ((Ready pace)))
(every Makes_small ((make (fn seeds.Pace machine.Machine))) ((pace seeds.Pace)) ((Ready pace)) (machine.Small (make pace)))
```

The first says what the function may rely on, the second what a statement about it means.
Rattle checks both against the Rattle function and the definition in AnTT. A selection then reads

```
(name doubled ((pace seeds.Pace)) (counters.chain (seeds.paced pace) (seeds.paced pace)))
(state (openers.Makes_small doubled) (each) (state (machine.Small (seeds.paced each))))
(bind m (openers.both doubled one other))
```

`framework/scenarios/opened` has all of it.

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

## Show what it is good for

That a package is true does not make it useful, and nobody searches for a use on your
behalf. A package is merged by machine if one of these holds:

| Kind | What the machine sees |
| --- | --- |
| `joins` | A `know` without premises says that two terms are equal, in words the library had before, for inputs of any value. Two groups of equal things become one. |
| `splits` | A `know` without premises says that a term the library had is equal to a combination of at least two pieces, and each new piece has an `impl`. A piece that could be left out, so that something known remains, does not count. It need not be faster, and nobody has to know yet what the pieces are good for. |
| `retires` | A `recast` without conditions shows that an old entry follows from newer ones. For an `impl` every case has to end in one earlier recast of it, since the old one may have been the faster way. |
| A case | The package brings a selection under `case/` that needs it. |

A package that rests on `untold`, of which nothing is said, is left for a person here.

A case is one of two things:

- **`case/problem` and `case/log`**: a problem in words the library had before, which could
  not be built without the package and is built and proved with it.
- **`case/log` alone**: a selection for EVOLVE's own engine, as in `evolve.config`. It has
  to beat the default engine in [a race](docs/admission.md). If the package uses another
  one that brings such a case, it has to beat that one instead, so a wrapper around
  somebody's work gains nothing. It does not have to be the best there is: another way
  that beats the default is worth having, since others can build on it.

`./evolve case <name>` tries it. `./evolve admit --eligible <name>` proves the package, tries its case and asks everything else that the
machine asks here, in one run. Each command checks the whole toolchain against its release first, so on a slow disk that saves minutes.
In the library of another project, `admit --eligible` proves the package and realizes contracts that it can serve, for at most five
minutes, and `case` is a run of its own.

Several packages can come in one pull request if they belong together. At least one has to be
good for something by itself, in words that the library had before. The words of the other new
packages do not count as known, until those have shown what they are good for themselves. Each of
the rest has to be needed by one that counts: as the pieces of what it splits, or in its case.
A law that only mentions a new word does not show what the word is good for. If a single package fails,
none is merged.

The two directions cannot undo each other. To split a term or to join two only adds an
equation, both forms stay, and an equation that is there already is `known`.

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
  (decided by joins)
  (verdict eligible))
(admit finder_in_place
  (impl find_in_place covered)
  (decided by nothing)
  (verdict case))
```

- `known` marks what the library already gives: the engine derives it from what is there,
  or the library's rewrites already join its two sides. The search has limits. What slips
  through can be joined later, by the next contribution.
- `name` marks an equation that only gives a name of the package to something.
- `vacuous` marks a declaration whose conditions on numbers no value was found to meet.
- `unshown` marks a new meaning that no `splits` needs, an `impl` of an old term, or a
  `recast` whose steps do not get to the old entry. `covered` marks an `impl` of something
  the library can already compute. Both can still be shown by a case.
- `circular` marks a `recast` that rests on the entry itself. `unmeasured` marks one that
  would replace an `impl` by something that may be slower.
- `eligible` can be merged. `case` can be if the case holds. Anything else is `review`.

A package that is another one under other names is turned away. So is one that comes with
a second package.

A package is judged against the packages that do not use it, and packages that are
proposed together are judged together. Two packages in turn can give a term a second
implementation: one computes a meaning nobody knew, and a later one proves it equal
to a known one. That is new knowledge, and the default stays what it was.

## What a pull request may contain

A pull request that adds up to eight new packages, with only `package.evolve`, `src/**.rt`,
`specs/**.antt`, `proofs/**.antt`, `lemmas/**.antt`, `case/problem` and `case/log` as plain files,
is decided by machine. So is one that changes `evolve.config` and nothing else. `./evolve lane BASE HEAD` tells
you which way a change goes before you open it.

Everything else waits for a maintainer: a change to an existing package, to `framework/`,
to the workflows or to this file. A failed check blocks the machine path and never widens
it.

Source files carry no comments.
