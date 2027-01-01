# Use EVOLVE

The [README](../README.md) says what EVOLVE is for. This is how to work with it. [The protocol](protocol.md) has every form and reply.

**Read the copy in your project, `evolve/docs/guide.md`.** It fits the version you have. On GitHub's main this page can be ahead of the newest
release.

## What the library holds

A package under `library/` declares five kinds of thing.

| Declaration | Says |
| --- | --- |
| `(mean NAME (BINDERS) SORT)` | `NAME` is a mathematical object of that sort, defined in AnTT. |
| `(know NAME (BINDERS) (PREMISES) (CONCLUSIONS))` | For every value of the binders, the premises give every conclusion. |
| `(impl NAME (BINDERS) (PREMISES) TERM SORT)` | The Rattle function `NAME` computes `TERM` whenever the premises hold. |
| `(recast NAME ENTRY (CONDITIONS) (BY) (STEPS)...)` | An entry that is already there follows from the entries `BY`. |
| `(every MEAN (BINDERS) (OWN) (FACTS) CLAIM)` | `MEAN` applied to the binders means that `CLAIM` holds for every value of the `OWN` binders that has the `FACTS`. |
| `(opener IMPL ARGUMENT (NAMES) (FACTS))` | The argument of `IMPL` is a function that opens a part. It is only called with values that have the `FACTS`. |

Nothing in the engine knows what a byte string, a fold or a block size is. A
`mean` can be a function, a property, a relation or a class of functions. A `know`
whose conclusion is `(same L R)` is a rewrite, usable in both directions at any
site that fits. A `know` with any other conclusion is a fact that premises can be
derived from. A binder that no site determines is a parameter of the step.

Only a proved equality replaces a term, and only where its premises are proved.
A one-way statement is a fact: it can satisfy a premise, and it never rewrites.
A value that only refines another takes its place where the caller asked for the
relation, and a statement that a function preserves the relation carries it through
that function. `framework/scenarios/refined` does this with a contributed relation.

A binder can be a function or a property, so one statement speaks of every member
of a class. `rows.each_fuse` holds for any two functions, and
`process.kept_through` says that whatever each turn of a process preserves, the
whole run preserves, for any property and any process.

Knowledge needs no use to be found. A statement with no implementation behind it is
offered at every term it speaks of from the moment its package is there.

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

## State a range of numbers

A setting that works for many numbers needs no line for each. Give the statement a premise that compares:

```
(know limit_2 () () ((Limit 2)))
(know limit_4 () () ((Limit 4)))
(know limit_any ((n Nat)) ((le n 65535)) ((Limit n)))
```

A selection may now use 384, and 70000 is refused. Premises can use `le`, `lt`, `same`, `not`, `add`, `sub`, `mul`,
`div` and `mod`, so `(same (mod n 64) 0)` asks for a multiple of 64. EVOLVE checks the number and never proposes one
from the range: your search picks it. Keep a few single values as starting points, since `candidates` and `parts` list those.

## Let a search look inside a name

A `mean` that names a finished engine hides its parts: `parts` finds no open place in it. State what it stands for:

```
(know usual_is () () ((same usual (chain (delay 3) tally))))
```

The proof is `refl`, and it fails when only one of the two is changed. The step `(rewrite SITE PACKAGE.usual_is 0 forth)`
then puts the whole term in the name's place, and `state` prints it. Put a new name where you want to vary a part, and ask
`parts DEPTH (PARAMETER TERM)`.

## Restructure what is already there

Knowledge can be merged, split, generalized and recombined after it was admitted. A
package adds the new form and says, entry by entry, how the old one follows from it:

```
(know gate_gate (...) ((Joins a c e) (Joins b d f)) ((same (gate a b (gate c d x)) (gate e f x))))
(impl gate_loop ((a Nat) (b Nat) (x Bytes)) () (gate a b x) Bytes total)
(recast fuse text_fused.fuse () (gate_fold gate_squeeze gate_gate gate_fused joins_01 joins_10)
  ((rewrite (yield 1) passes.gate_squeeze 0 forth) ...))
(recast fold_run text.fold_loop () (gate_fold gate_loop) ((rewrite (yield) passes.gate_fold 0 forth)))
```

`(recast NAME ENTRY (CONDITIONS) (BY...) (STEPS)...)` claims that `ENTRY`, with its
binders, premises, conclusions and promises as they were, holds whenever the
conditions do, by those entries alone. The engine replays the steps with nothing
else at hand and writes the old statement as a theorem, or the old implementation as
a function with the old contract. Rattle proves it, and it stays in the library.

- With no conditions, the old entry stops being a choice of its own where its replacement does as well. For a statement that means that one
  of those that replace it gives the same from the same premises. Then `offers` lists the old one
  apart, as `(restructured SITE WAY (by NAME)...)`, and `parts` and `candidates DEPTH` leave it out. Otherwise both stay in all lists, since
  a more general statement must not take a choice away. The old one keeps its name, its
  identity and every program that uses it, and it can still be taken as a step.
  In `parts` and `candidates DEPTH` a statement about numbers alone stays too, such as
  `(Limit 64)`: it is where a search starts, and a range proposes no number.
- With conditions, the old entry stays, since it still says more.
- Conditional recasts add up. A recast can end in cases, which map every setting of
  the old entry to the replacement that serves it:

  ```
  (recast fold_run text.fold_loop () (snug.fold_snug gappy.fold_gappy which_scan which_snug which_gappy which_two)
    ((cases (whole.which x) ((pick (yield) snug.fold_snug)) ((pick (yield) gappy.fold_gappy)))))
  ```

  `snug` and `gappy` are separate packages, and neither mentions the other. `whole`
  proves that `which x` is always 0 or 1 and that each answer brings the condition of
  one of them. For an implementation the choice is computed when the program runs.
  If a case is missing, the bound has no proof and the old entry stays.
- A recast is an entry too. It can be picked, taken as a step, and listed under what
  another recast rests on. What is recast is always the entry itself, and a recast
  that only renames another is `known`.
- One entry can have several recasts, and the entries it was recast by can be
  recast in turn.
- If what a recast rests on is revoked, the old entry is a choice again.

`through STEP` spells a step in the new terms, and `general` does it for every step
already taken, so an old search goes on from where it was, with the new parameters
open to it. `framework/scenarios/restructured` merges the equations, facts and loops
of five packages into one family, and then recasts that family by another.
`framework/scenarios/collective` is the example above.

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

## Pass functions

An input, an argument of an implementation and a parameter can be a function. A
sort `(fn Bytes Bytes)` is realized through a trait. There is one for each number
of arguments, made when it is needed, so there is no largest number. A
program can take a caller's computation and a library loop can take any function
the program can build:

```
(problem
  (inputs (input Bytes))
  (yield (rows.joined (rows.each text.fold (rows.each text.squeeze (rows.rows input)))) Bytes)
  (promise total))
```

`within` opens the body of a function and takes a step there. Its argument gets
the name you give it, and every question can be asked inside:

```
(do (rewrite (yield 1) rows.each_fuse 0 forth))
(ask within (yield 101) (row) offers)
(do (within (yield 101) (row) (rewrite (yield) functions.compose_is 0 forth)))
```

Parameters belong to the whole program. One that a body opens can be restricted or
bound anywhere, and `domain` gives the same joint choices inside and outside.

State works the same way. `process.serve` runs a turn function over a list of
events and carries the state, and `framework/scenarios/service` builds a small
service from a contributed turn.

## Ask for something with memory

A program can be a thing that lives on: it has a state, takes events one by one and
answers each. The caller says what it has to keep to and never what it remembers:

```
(problem
  (inputs)
  (params (m machine.Machine))
  (require (machine.Small m))
  (yield m machine.Machine)
  (ensure (machine.Small result))
  (promise total))
```

`evolve realize` writes a crate whose function makes such a machine. Your program calls it
once and steps the result for as long as it runs. A machine can be made of others: with a
statement that a join keeps a promise if its parts keep theirs, EVOLVE proves the whole
from the parts. `framework/scenarios/held` does this with three machines.

A machine can also be an input, so that your program supplies a part of its own and EVOLVE
finds what goes around it. Say what your part keeps to under `assume`.
`framework/scenarios/supplied` does that.

A row of parts, each around the next, can be long. EVOLVE writes one as several functions, each with its own
proof, because the Rattle type of a part roughly triples with every part inside it, and the compiler refuses
one that is too large. There is nothing to set. `framework/scenarios/consumed` does this with 24 parts.

A machine is given away when it is used, so it cannot be used twice: such a selection is
refused as `given-away-twice`.

A step can also take a machine and give an ordinary value: it runs the machine and says what came out. A
problem from bytes to bytes that leaves the machine open then becomes a program, so a part with
a memory can be tested or measured by a proved program of its own. The function takes machines by value and
borrows everything else, as in `fn try_once<level l, M: Machine<l> + Drop<l>>(m: M, input: &Vec<u8>) -> u64`.
`framework/scenarios/consumed` does that.

### Report what nobody proves

To count or to time something, a program does not need a theorem about its answer. Let the step return `untold.Untold`:
bytes of which nothing is said. Its meaning is the one value `untold.untold`, so the contract takes a
line, and no loop needs an invariant for what it counts:

```rust
pub fn play<level l, M: Machine<l> + Drop<l>>(m: M, input: Vec<u8>) -> impl Untold<l> + Drop<l>
    ensures { result-Untold.meaning result ≡ specs.played (M-Machine.meaning m) input }
```

with `played _ _ = untold` in AnTT, and `untold::keep(bytes)` at its end. A problem that yields it from bytes
becomes a program that writes those bytes. `realize` then answers `(program yes)` and `(output untold)`: it is
proved that the program reads its input, writes its output, does nothing else and has no undefined behavior, that
the part keeps what the step asks of it, and with `total` that the step ends. **It is not proved that the bytes are right.**
A number that such a program prints is a claim of whoever wrote it. The package `untold` comes with EVOLVE, and
`framework/scenarios/untold` has a small game.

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
| `(put SITE MEMBER)` | Puts a member that `place` lists at the site, as it is printed. What it leaves open becomes places of its own. |
| `(instead K STEP...)` | Replaces step `K`, or drops it, and replays the rest. Steps that no longer hold are reported as lost. |
| `(mark NAME)`, `(back NAME)` | Keeps a branch and returns to it. |
| `(assume ATOM)`, `(withdraw ATOM)` | Changes what the caller promises. Steps that relied on it are lost. |
| `(package ...)` | Adopts a package into the open program. |
| `(revoke NAME)`, `(restore NAME)` | Forbids a package or an entry, or allows it again. Steps that used it are lost. |
| `(ask QUESTION)` | Asks. |

## Ask

| Question | Answer |
| --- | --- |
| `offers [SITE]` | Every rewrite, fact and implementation that fits, with what it binds, what it leaves open and what each premise needs. |
| `becomes SITE` | The same for this site alone, and for each rewrite that is ready the term that it leaves there. |
| `everywhere SITE` | The statements that fit any term of the sort at this site. `offers SITE` only counts them. |
| `changes` | The offers that the last step lost and gained. |
| `misses SITE` | The statements that almost fit there: where the form parts, what stands there and what is wanted. [What to do then](#go-from-a-miss-to-a-rewrite). |
| `enable SITE WAY` | What stands between a transformation and this site: for each premise, the statements that would give it, and the restriction that would, with how many of the remaining choices it keeps. |
| `sufficient ATOM` | Each statement that gives this fact, what it would set the open parameters to, and what it needs in turn. Also each equation that turns it into a fact that is proved. |
| `lacking ATOM` | Why a fact is refused as unproved: the smallest facts under it that nothing gives, and with which numbers each of them holds. |
| `candidates` | For a problem with parameters: every complete selection that the library lists values for and that meets the problem, one log each. |
| `candidates DEPTH (PARAMETER TERM)...` | The same with parts combined: up to that many statements may rest on each other. Hold one part fixed by naming it and leaving the other as a new name. |
| `parts DEPTH (PARAMETER TERM)...` | The place to start in a large library: each open place once, with what fits there and the places that each choice opens in turn. A part that takes parts of its own kind points back to its own place. |
| `resting PACKAGE DEPTH (PARAMETER TERM)...` | Of those, only the complete ones that this package takes part in. A way to narrow a long list down. |
| `turned ATOM` | The same fact across every equation that fits it. |
| `within SITE (NAMES) QUESTION` | Any question, asked inside the body of a function. |
| `domain [ATOM...]` | The joint values that the open parameters may still take, and how many also satisfy the atoms. |
| `place SITE` | What the contract asks at this place, and everything in the library that is proved to give it, also after one is chosen. It reads what the entries record and searches for nothing. |
| `class SITE` | The equal forms of a term and which of them can run. |
| `general` | For each step taken, its form through every recast, the wider families that contain its result, and the parameters at which they do. |
| `apart STEP STEP...` | Which of these steps compete. |
| `uses NAME` | Every statement, implementation and recast that a name takes part in. |
| `through STEP` | The same step by way of each recast of the entry it uses, and whether it ends at the same term. |
| `state`, `sites`, `check`, `plan`, `history`, `entries` | The program, its sites, the premises relied on, what would run, the steps so far, every library entry that the result rests on. |
| `audit` | Whether the board and the verdicts agree with starting over. |

A premise is `proved`, `refuted`, `unproved`, `unfinished` or `waiting`. `unproved` means that no
derivation was found within the depth of the request, so a later contribution may
prove it. `unfinished` means that the search stopped at its limit of 1,024 goals before
it had tried everything within that depth. Goals are tried from the shallowest
derivation to the deepest. `waiting` means that it depends on a parameter nobody has chosen.

When a selection that you wrote is refused as unproved, `ask` and `realize` say on standard error what is missing under that fact,
or that only the depth is. If the fact follows from a
proved one across an equation, they print the `derive` step that carries it over. Numbers need none: a fact about 8 holds for `(add 4 4)`. In a session, copy the fact from the refusal and ask `lacking`. The answer
`(gap (Limit 5) (holds (Limit 2) (Limit 4)))` says that the parts fit and that only the number is unknown. A `gap`
with nothing under it holds with no other number either, so look for another part there. A `gap` with `(every ...)`
under it is a fact about a function, which no search here proves by itself: give it with `(state ATOM (NAMES) STEP...)`.

Choices at different places do not depend on each other: `parts` tries together whatever has to agree, and shows
only what does. So the list is as long as the choices added up, not multiplied. Write down the term that you chose and ask
`candidates DEPTH (PARAMETER TERM)` for the whole log, with the `state` steps that it needs. A log written by
hand without them is refused as unproved, so ask for it instead.

When no complete log is found, the list ends with the facts about functions that the search needed and could not prove,
as `(gap ATOM (every ...))`. Some may be false: that function does not fit there. If one holds, prove it once as a `know`
of the package that has the function, and every later search finds it, or give it in this log with
`(state ATOM (NAMES) STEP...)`. It may not be the only thing missing.

A list that is not complete says so before its first entry. `(stopped depth)` means that more statements
could rest on each other: ask with a greater depth. `(stopped budget)` means that `candidates` has more, and
`(stopped goals)` that the search ended before it had tried everything: raise `--budget`, which extends both, or
hold a part fixed and ask about the rest.

Parameters whose values cannot be listed are judged as a whole. `(ask domain (le
room 32))` says whether every remaining value satisfies the atom, whether none
does, or that it is unresolved. The statements that decide it are the library's:
`library/order` gives the ones about numbers.

Give the parameters values, as in `(ask domain (same a 51) (same g 65))`, and `domain` says whether they are allowed together, and
which condition fails if they are not. For a parameter with a [range](#state-a-range-of-numbers), `(ranges ATOM (by RULE (needs ...)))`
names the comparison that a value has to meet, and `tied` what has to hold between parameters, so your search can draw from them. To try many points, `bind` them in an open
[session](#keep-a-program-open).

An answer that may be incomplete says so: `domain` names the statements that could
give more values, `class` says whether it is exhausted, and `offers` lists apart the
equations that fit everywhere.

### Go from a miss to a rewrite

`misses SITE` shows what almost fits and proves nothing. What you do next follows from the reply. Say `scale_sum` gives `(plus x (shift x k))` a
better form, and the program has `(plus a (shift b 3))`:

```
(misses (yield) (same-head 1)
  (miss sums.scale_sum 0 forth (fits 4 of 5)
    (parts (yield 101) (stands b) (wanted a) (since x (yield 01)))))
```

- **`fails`:** with these values it can never be taken. Leave it. That goes for two different numbers, too.
- **`parts` with `since`:** two places have to hold the same value, and either can be the odd one. If a statement in the library says that they are the
  same, rewrite one of them by it first. If it only holds under a condition, state the wider form with the condition as a premise:

  ```
  (package sums_more
    (use sums)
    (know scale_sum_of ((x Nat) (y Nat) (k Nat)) ((same y x)) ((same (sums.plus x (sums.shift y k)) (sums.lean x k)))))
  ```

  Then `enable` shows whether the program meets the condition, here `(same b a)`.
- **`(exchanged fits)`:** first comes a rewrite by a statement that lets the two arguments change places, as `algebra.add_commutes` with
  `algebra.swap` allows for `add`. If there is none for this operation, state it, and expect that it may be false.
- **`(fits-below SITE)`:** something stands between. Look for a statement that moves it outward, or state one.
- **`asks`:** the form is not all. These premises are left to prove once it fits.
- **None of these:** the term is another one, and the statement is not for it.

**Never let the caller promise something so that a rewrite fits.** Whether two inputs are the same, only the caller can know. `(assume ATOM)` changes the
problem, and the result then holds only for callers who keep the promise. If the contract does not say it already, the rewrite is not for this program.

What you state goes into a package of your library, with its proof beside it. `evolve admit` checks the proof.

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
| `(open NAME SORT)` | Makes a new parameter. `put` writes these steps for what a member leaves open. |
| `(restrict ATOM)` | Adds a condition on the parameters. |
| `(pick SITE IMPL)` | Chooses the implementation for a site. |
| `(share NAME SITE)` | Names the value at a site, so that every equal term uses it and it is computed once. |
| `(within SITE (NAMES) STEP)` | Takes a step in the body of a function. |
| `(derive ATOM PATH RULE INDEX forth\|back (BINDER TERM)...)` | Proves a fact by rewriting it into one that is proved. Later steps can rely on it. |
| `(state ATOM)` | Proves a fact from the library and keeps it. Needed when a premise leaves a value open that only a statement with binders gives, since such a value is looked for among the facts. `candidates` and `parts` write it where it is needed. |
| `(name NAME ((ARGUMENT SORT)...) TERM STEP...)` | Names a function that opens a part. `TERM` speaks of its arguments alone. The steps are taken in its body. |
| `(state ATOM (NAMES) STEP...)` | Proves an atom that an `every` explains, for values of any kind called `NAMES`. The steps state facts about them first. |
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
term that nothing computes. It also names every pick inside a term that the plan
never reaches, as `idle`.

With `(promise total)` the program has to end without a panic for every input. Only
implementations declared `total` are used, and Rattle proves the promise.

`evolve realize -p PROBLEM [-l LOG] NAME OUT` writes the selected program as a
Rattle function with its proof, has Rattle verify it, and keeps in `OUT` the
problem, the steps, the plan, the library entries, the source of every crate that
was proved, the order to build them in, and a record of their hashes. A problem from
bytes to bytes also becomes the executable `OUT/NAME.run`, which reads standard
input and writes standard output. `evolve run OUT NAME` checks the record and
starts it.

If you link the function into a program of your own, `realize --unlinked` leaves out the last verdict, which goes over
every proof once more. Your own link then has to end in `rattle verdict` over the same crates, with all their proofs: that is
where an axiom or a foreign function is refused, and until then nothing has judged the whole. Such an `OUT` has no record,
so `run`, `rebuild`, `activate` and `adopt` refuse it.

## Operate

Commands that build take turns in one `EVOLVE_HOME`: a second one waits for the first.

The first command of a version proves and builds EVOLVE's engine, which takes minutes. It is then kept in `~/.cache/evolve/engines` for
your other checkouts and worktrees, up to three versions. An empty `EVOLVE_HOME` starts from there. Each part is taken only if everything
it was made from is the same, and anything else is proved again. A kept engine that is cut or damaged is named and not used, and
the one that is built instead takes its place. `EVOLVE_ENGINES` names another place, and an empty value turns this off. Like
`EVOLVE_HOME`, let nobody write there whom you do not trust.
Give each its own home to run them side by side.

| Command | Does |
| --- | --- |
| `rebuild OUT DEST` | Proves and builds a realized program again from the sources it carries, without the library or a network. |
| `artifacts CRATE` | Prints the directory of a built crate's compiled files, so that another Rattle build can link it. Copy the whole directory before the next build, and put the crate's sources from `OUT/crates` at `CRATE/src/lib.rt` of that build, where the files expect them. |
| `activate OUT NAME SLOT` | Makes a realized program the live one of a slot. A program that is already running keeps its own executable. An activation that is cut off leaves the earlier program live. |
| `rollback SLOT`, `live SLOT` | Return to the program before, and run the live one. |
| `revoke NAME`, `restore NAME` | Forbid a package or an entry in this home. Nothing that rests on it can be selected, realized, run, rebuilt, adopted, activated or rolled back to until it is restored. |

`live` runs exactly the program whose permission it checked. A `revoke` counts from the next start on and stops nothing that runs already.

Permission is separate from proof. Revoking an entry changes no statement, and the
programs that rest on it are kept.

## Use only what is proved here

`ask` and `session` read every package of the library, also one that nobody has proved yet, so that you can try an entry before you
prove it. `realize` proves what it uses. If you act on the answers without realizing anything, say `--proved`:

```sh
./evolve session --proved -p PROBLEM
./evolve proved
./evolve proved text_swap
```

- A package takes part if this home has a current proof of it and of everything under it. For Rattle that is the proof of its files,
  the proof of what its entry declares, and the verdict on both. The question is the one `admit` asks before it proves something, so what
  `admit` would prove or judge again is left out.
- What is left out is named on standard error, with the reason. `evolve proved` prints a line for each package, or for each that you name.
- Nothing is proved to answer this, and no prover is started: the files are compared with those that the proofs rest on. Run `evolve admit NAME` for what is missing. `admit` proves the files of what `NAME` rests on
  too, and need not reach a verdict on what those packages declare, so name them as well.
- A `(package ...)` that is handed in as a form ends the session with status 1, and `ask` refuses it. `(assume ATOM)` stays, since it is
  the caller's promise and no statement of the library.
- A home does one thing at a time, so this question waits while something is proved in it. To keep a home free, prove in one on top of it: `evolve beside HOME`
  starts that, `EVOLVE_HOME=HOME evolve admit NAME` proves there, and `evolve take HOME NAME` takes the finished proofs over. It believes that home, as `kept`
  believes a file, and is for packages that Lean proves.
- The library is read once, when the session starts. What is proved or changed later does not reach a session that is open.

## Keep a library of your own

`-L DIR`, or `EVOLVE_LIBRARY`, adds a directory of packages that lives somewhere
else. Its packages use the ones here, are found by the same questions and verified
by the same `admit`, and nothing about them leaves your machine.

```sh
./evolve -L ~/private admit tally
./evolve -L ~/private ask -p PROBLEM offers
```

### Take what others share

```sh
./evolve fetch mine
./evolve fetch mine NAME
```

The first lists what is shared, and the second adds a package to the library at `mine`,
with the packages that it uses. Use that library with `-L mine`. In a repository with an `evolve.host`, give the
directory of its library and send the change as a pull request like any other.

- **The website is not trusted.** What arrives has to have the source that the list named,
  and hold no other files than a package may. It is then proved here, against your
  library and your toolchain, in a sandbox without a network. Only then is it added, all of it or nothing.
- **Nothing is replaced.** If you have another package of that name, the command stops. If
  several are shared under one name, it lists them and you choose with `NAME@SOURCE`.
- **Fetching says which project takes what.** The request holds the name of the list or of a source, and the key of your
  machine, by which the website [knows your project](#connect-a-machine). `EVOLVE_SHARED` names another place to ask.

Where no sandbox can be had, `fetch` adds nothing, and `evolve fetch NEW_DIR NAME --unproved`
puts the sources, with all that they use and you do not have, in a directory of their own for you to read. Nothing is run and nothing
is proved. If you trust them, `evolve -L NEW_DIR admit NAME` proves them without a sandbox.

This needs `curl` and `bubblewrap`. After it was added, a package is treated like one of
yours, so later builds prove it again outside the sandbox when they have to. [What that
means](trust.md) if somebody wants to deceive the prover is the same as for every contribution.

#### Give Ubuntu's `bwrap` a sandbox

Ubuntu 24.04 lets only programs with an AppArmor profile start a sandbox, and `bwrap`, from the package `bubblewrap`,
comes without one. Ubuntu has a profile for it in another package. Whoever administers the machine turns it on once:

```
sudo apt install bubblewrap apparmor-profiles
sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
bwrap --unshare-all --ro-bind / / true && echo works
```

This is a change to the whole machine: every program may then use `bwrap` to start a sandbox. What runs inside
gets no more rights than before, and the restriction stays on for everything else. To undo it, run
`sudo apparmor_parser -R /etc/apparmor.d/bwrap-userns-restrict` and delete that file. If the machine has a profile for
`bwrap` of its own already, ask whoever made it instead.

### Connect a machine

The library is open to projects that share: those whose default branch passed Graphide with a `SHARE` beside the packages. A package need not be there yet. `fetch` and `find` connect your machine when they first need it, and
again after about 30 days:

- The machine makes a key and keeps it in `~/.config/evolve/keys`, where only you can read it. It goes to the website
  with every `fetch` and `find`, and nowhere else.
- To show which project it belongs to, the command starts the workflow `evolve-key.yml` in your repository with your own `gh`. `evolve
  init` writes that file and you commit it. The run sends the website the hash of the key and a token from GitHub, which names the
  repository, its owner, the branch, the commit, the workflow and the account that started it. In a public repository everyone can
  read that run, and in it the hash.
- A job of your repository with `permissions: id-token: write` connects by itself.
- A key works until it expires, also for somebody who lost access to the repository meanwhile. If your project stops sharing, all its keys
  stop with the next run of Graphide on the default branch.

### Ask what others found for your problem

```sh
./evolve find -p PROBLEM [-l LOG]
```

This asks the website which shared packages speak of the same things as your problem and as what it still lacks: a statement or an
implementation often fits but for one condition that nothing here proves, and then a package about that condition is what you want. Each comes back as
`(found NAME@SOURCE)`, those that speak of the most of them first. Whether one fits is for your machine to say:
`fetch` it, and ask for `offers` or `candidates`.

This command says something about what you work on. It sends two things, and prints what they are before it does:

- **Which shared things your problem names, and which stand in the conditions that nothing here proves** for what fits it. With a
  `LOG` also what that selection has brought into the program. 64 at most, those of the conditions first, each as its identity, which is a
  hash. The website knows which shared declaration each one is, so it learns what your problem is
  about, and something about how far you are with it. A declaration is shared if its package is on the public list with the source that you have, `.md` files aside.
  That includes a package of your own once you have shared it.
- **Which project asks**, by the [key of your machine](#connect-a-machine).

It never sends the problem or its shape, a selection, any code, or the name or the identity of anything that is
not shared. What is left out for that reason is printed as `(not asked about ...)`.

It goes from your machine to the website directly, so nobody else can read it.
