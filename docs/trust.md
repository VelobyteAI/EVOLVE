# What EVOLVE proves, and what it takes on trust

EVOLVE's engine finds, selects and writes programs. It proves nothing itself.
Rattle and AnTT check every statement the library holds and every program built
from it, so a fault in the engine can stop you from getting a program, and cannot
get you a wrong one that passes.

## What is proved

**Of every statement in the library.** A `know` is an AnTT proof of exactly the
statement that its entry declares. Admission generates the statement from the
entry, as the engine reads it, and has AnTT check the contributor's proof against
it. A proof can use no axiom and no hole.

**Of every implementation in the library.** An `impl` is a Rattle function proved
to return the declared term whenever its premises hold, and to do no input or
output. Admission proves a generated wrapper that has exactly the declared
contract, and then has Rattle reach a verdict on a program linked with the package,
everything it uses and that wrapper. A library alone can pass Rattle's checks with
a false contract, for example through a function that it declares and never
defines. Only the verdict rules that out.

What is proved is not proved again. Rattle proves a package against what the
packages under it show: their interfaces, layouts and specifications, never the
bodies of their functions. So a new body under the same contract leaves every
proof above it standing. The body gets a proof of its own and a verdict
together with a package that uses it. EVOLVE compares what is shown by content. If
that comparison ever missed something, Rattle's verdict on the next program would refuse the
proof as out of date. A program that EVOLVE realizes, and its own engine, always get a verdict
on the code of everything in them.

**Of every restructuring.** For a `recast` admission generates the old entry's own
statement and a proof of it that cites only the entries the recast lists, or a
function with the old implementation's contract that calls only those. Rattle checks
it. A recast by cases has a proof that its cases leave nothing out, and one for each
case. For an implementation the generated function computes the case, so it keeps the
whole of the old promise for every input.

**Of what leaves the offers.** `nothing_is_lost` says of the function that retires
entries: whatever holds of every entry that is still offered, and passes from what a
recast rests on to the entry it recasts, holds of every retired entry. So a retired
entry always goes back, through recasts, to entries that are offered.
`rest_is_offered` says that no other role leaves the index. Rattle proves that the
running functions compute what these theorems are about. That the recasts handed to
them are the ones that were shown is the session's doing and has no proof. Nothing is
deleted, and a retired entry can still be used by name.

**Of what a contribution adds.** That it joins, splits or retires something is read off
statements that are proved. That a case could not be built before rests on the engine's
search, and that it can be built now is proved. That one engine is faster than another is
measured. None of the three makes anything count as true.

**Of discovery.** The functions that index the library, match a site and keep the
board are proved equal to their specifications, and about those specifications
these theorems hold for every library and program:

| Theorem | Says |
| --- | --- |
| `find_is_every` | Looking a term up in its class finds what trying every role of the library finds. |
| `refresh_is_scan` | Refreshing the board of one program for another gives the scan of the other. |
| `grow_is_scan` | Adding the matches of new roles gives the scan of the larger library. |

They cover which roles fit which site and with what bindings. Whether a premise is
proved is computed by the solver, whose twin specifies it, and remembered by the
session, which has no proof. `(ask audit)` compares both with starting over.

**Of every realized function.** `evolve realize` writes a Rattle function that
calls the selected implementations, and a proof that it returns the term of the
problem, or meets the problem's own `ensure` clauses, under the problem's
assumptions. The proof cites the library's statements for each rewrite and each
premise. Rattle checks it, and gives a verdict on a program that the function is linked into, so nothing under it
may be assumed: a foreign function or an axiom is refused. The function, and every crate under it, also states and
proves that it does nothing but compute and allocate, so a caller that limits effects
can use it. That statement is left out where an implementation takes a function, since
the caller's function may do anything, and for packages that use `evolve` itself.

**Of every realized program.** A problem from bytes to bytes with no assumption
also gets an executable, with a verdict that covers the whole of it:

- It only reads standard input and writes standard output.
- If no call fails, it reads all of the input, and what it writes stands in the
  realized relation to what it read.
- If a call fails, it exits with status 1.
- It has no undefined behavior.

If `realize` answers `(output untold)`, the second of these says only that it reads all of the input: nothing is
proved about what it writes.

`evolve run` checks the realization against its record before it starts the
executable. The record covers the problem, the selection, the plan, the library
entries, the source of every crate that was proved and the executable. It guards
against drift, and not against someone who can rewrite the record.

**Of names under the limit `written`.** A large shared value then stands by its name in premises. After every step a function goes through all
shared values, and a step that it does not pass is refused. Rattle proves that the function computes `all_apart`, `all_stand` and `agrees` of
`framework/engine/specs/Standing.antt`, and these theorems say what a yes means, for every program:

| Theorem | Says |
| --- | --- |
| `every_name_opens_right` | With the names in it replaced by their values, what stands for a shared value is that value written out. |
| `what_agrees_means_the_same` | The same for a premise that is asked: with its names replaced, it is the premise that was meant. |
| `nothing_loose_behind_a_name` | A value that stands by its name depends on no open parameter. |

A premise that does not pass is asked as it was given, with nothing written out. Not covered, and only tested against sessions without the limit:
that the names of inputs and parameters handed to the function are all there are, that sorts are written out whole, up to 65,536 parts, and that
`bind` and `share` make the session forget what it remembered under a name that can now mean something else, and that `changes` says every offer
that differs after a step. It looks again at every value whose own matches changed or whose bindings are written differently than before the step. That has no
proof; it was compared with two full `offers` after each step of many sessions. The theorems speak of one table of names. Assumptions
and derived facts are written with names once and kept while the values behind the names are rewritten. They stay true because every step keeps its value
equal, which is what the steps are checked for and not what these theorems say. Under the limit the matcher can
miss a place where one binder stands for the same value twice, once spelled out and once by its name. `misses` says so with `(equal)`.

## What is not proved

- **That a meaning is the one you want.** `text.clean` means its AnTT definition
  in `library/text/specs`. A proof is about that definition and not about the
  name. Read the `specs/` of what you rely on.
- **That a program ends, unless it was promised.** Without `(promise total)` a
  contract holds if the function returns. With it, Rattle proves that the function
  ends and does not panic. Neither rules out running out of stack or memory.
- **That a program is fast.** The engine ranks nothing. `evolve race` compares two
  engines on work drawn at random, on one machine, and says nothing beyond that.
- **That the session keeps its books right.** Replaying, sharing, slices, backward
  questions and the memory of verdicts are Rattle without a specification. A
  fault there can show a wrong offer, and Rattle still refuses to build from it.
  Up to library-20261227.10 an offer could stay open in a session although a step had
  just proved what it lacked. Nothing false was built by it, but a search lost a choice.
  The scenario `operated/audited` asks again after each step of every session in the
  repository and compares the kept answers with fresh ones. That is a test and no law.
- **That a revoked entry is out of reach.** `revoke` binds the commands of one
  home. Someone with the executable can start it without them.
- **That a premise has no proof.** `unproved` means that no derivation was
  found within the depth of the request. It never means that none exists. A search
  that stops at its limit of goals says `unfinished`. Rattle proves that the search
  computes its specification, which has the memory and the limit in it. That a search
  which stayed below the limit missed nothing is not proved. `domain`, `candidates` and
  the values that `finds` lists try each premise under the same limit and do not say
  when one was cut short.
- **That a realized contract says what the problem said.** The engine writes the
  contract from the problem. Rattle proves the contract that was written, and it
  is in `OUT/crates/NAME/src/lib.rt` to read. Parsing, printing and emission have
  no proofs of their own.

## What is trusted

- **The home of your checkout.** `--proved` believes the stamps in `.evolve`, as `admit` does. Someone who can write there can
  forge one.
- **Whoever gives you finished proofs.** `evolve kept FILE` believes that the proofs in the
  file are the prover's, and so are its verdicts on the programs that packages were linked into. It compares each with the exact sources, the packages under it
  and the toolchain, so a proof or a verdict of something else never counts, but it cannot tell a
  proof from a forgery that carries the right hashes. Leave the file out and everything
  is proved from nothing.

| Part | What a fault there could do |
| --- | --- |
| Rattle and AnTT at the pinned release, every file of which is checked against the pinned manifest before a build, and all that [their threat model](https://github.com/anthropics/rattle) trusts | Accept a false proof, or build a program other than the one proved |
| `evolve` and `framework/toolchain/rattle.sh`, which choose what Rattle is given and decide that a step passed. Before they claim anything they compare the stamp of every proof with the sources it is about | Report a package or a program as verified, or let a package into `--proved`, when a step was skipped |
| `framework/filter`, whose statement says what reading and writing a stream means | Make the claim about a program's output mean less than it reads |
| The engine, for what it alone decides: whether an entry is canonical, whether a contribution is new, the order and names of crates | Send a contribution down the wrong lane. It cannot make a statement true |
| `framework/admission/admit.sh`, the workflow that calls it, the runner and GitHub | Merge something other than what was verified |

Rattle's authors say that it has had no security audit and should not verify code
from an adversary. The machine lane runs the prover on a contribution in a
sandbox with no network, no credentials and a read-only view of the checkout, so
a contribution that broke the prover could forge its own verdict and nothing
else. One that broke the prover and Bubblewrap could forge the decision that the
publisher acts on. Keep the machine lane to contributors you would let open a pull request.

## What a verdict of Lean rests on

A project whose packages [Lean proves](lean.md) has the same engine and the same home. In place of Rattle, its verdicts rest on this:

- **Only the text of a package counts.** EVOLVE compiles it itself, in a sandbox, with the packages under it as it compiled them. Nothing compiled that a package brings along is read.
- **The kernel checks everything again.** The judge is a process of its own that never opens a compiled file of a package. It reads its constants as plain text, replays each through
  Lean's kernel, compares every entry with the statement that `package.evolve` gives, and allows three axioms.
- **What the compiling process answers is checked, never believed.** Its answer has a channel of its own, so what a proof prints can't get into it. A program inside a proof runs in that process and can still
  write there, or put another text in place of the true one. The judge replays and compares whatever comes, so that gains nothing. Only the lines about steps and times are passed on unchecked, and no
  verdict reads them.
- **A compiled file holds what its text says**, or the package is refused by name. Another process compares all constants that the text gives. It gives none that are unsafe or partial, and no recursors,
  of which the process only asks that their type is in the same file. Such a file also holds what no text shows, such as simp sets, instances and syntax. A program inside a proof can forge all of
  that. It can make a later proof fail or mislead whoever writes it. It changes no verdict: the judge never opens the file, makes the recursors itself from the types, and refuses a proof that names
  a constant it wasn't given.
- **A definition above a forged one** may come out as something else than its text seems to say. With `definitions plain` it is then refused, since it differs from its own reading, in which no other
  package's compiled file is open. Without that line nothing notices, as with whatever stands before a definition in its own file.
- **A definition says what its line says**, where `evolve.host` has `definitions plain`. A list names the kinds of terms that a definition may be made of, and none of them runs code. One process
  elaborates each definition from that text alone, another compiles the file, and the judge compares type and value term by term. Without that line in `evolve.host` a definition means what
  compiling its package made of it, and what stands before it in the file can change that.
- **Verdicts come from `rules.sh` alone.** It runs as a process of its own and reads the project's settings itself. Whoever starts it can ask for the wrong thing, and nothing false counts by that.

Trusted remain Lean's kernel, Lean's elaborator for what a definition's text means, Lean and the dependencies such as Mathlib as they were built, Bubblewrap, the files in
`framework/provers/lean`, and whoever can write to `EVOLVE_HOME`, since the verdicts are kept there.

## Limits, by kind

**Limits that no change here removes.**

- **Not finding a proof is not a refutation.** Whether a statement follows from
  others is undecidable in general, so `unproved` means only that no
  proof was found, and that something is new means only that the engine did not derive it.
- **New is not useful.** A library has
  endlessly many true statements that do not follow from the ones it has, and most are
  of no use. The machine keeps out what repeats, and takes a true equation without asking
  what it is for.
- **Whether two meanings are the same is undecidable too.** The check
  for copies compares the text with the names taken out, and no more.
- **A measurement speaks for one machine and what was drawn.**

**Boundaries that are trusted.** A fault here hides an offer or misroutes a pull
request, and cannot make a statement or a program pass Rattle.

- **The session's bookkeeping.** Matching, refreshing after a step and growing by a
  package are proved equal to starting over (`refresh_is_scan`, `grow_is_scan`), so
  neither loses an offer. Undoing, sharing, slicing, assuming, revoking and
  remembering verdicts are built from those and have no theorem of their own.
  `(ask audit)` recomputes the board and every verdict and compares.
- **Which recasts count as shown**, which is the session's to compute, before the
  proved `retire` runs on them.
- **Parsing, printing and emission**, as said above.

**What is left to contributions.** The library's own form can express these, and
nothing in the framework has to change.

- **A correspondence that needs an argument**, such as an induction, goes into a
  `know` that a recast cites.
- **Coverage is never put together by itself.** Someone contributes the recast.
- **Equations are not tried by themselves for a premise.** `enable` and
  `sufficient` name those that would carry a proved fact there, and `derive` takes
  one.
- **State, histories and turns** are values that entries pass along, as in
  `library/process`.

**What the framework cannot express yet.** These need a change to it.

- An effect in the middle of a program, a system resource or a deadline. A
  long-lived server is realized as the function it computes and not as the process
  that holds the sockets.
- An implementation that returns a function, and a step in a function's body that
  relies on what the caller assumes.
- An executable for a problem other than one input of bytes, a result of bytes and
  no assumption. Every other problem is realized as a proved function.
- A race that another repository measures by its own cost, outside of the trial.

**Choices worth knowing.**

- **Shared values.** A recast may share a value, and then its generated function
  computes it once. `through` offers such a recast by its own name and does not spell
  its steps, since the name of the shared value could be taken at the site.
- **The form of the index is fixed.** A contribution can replace how a class is
  looked up and how its roles are tried.
- **A default can move.** A step that leaves a binder open takes the first value the
  library offers, in the order of the library. Write the value into the step to keep
  it.
- **The sort of a term is checked where it can be computed.** A term under a sort
  parameter is left to AnTT, which refuses a wrong one.
- **Retiring is not ranking.** An entry leaves the offers because others serve all of
  its domain, whether or not they are faster. It stays usable by name.

## What has not been exercised

- On GitHub the machine admitted packages, one of them from a fork, and refused a false
  proof and a condition that never holds. All of them came from the owner's accounts.
- One other project of the same owner builds on EVOLVE. Its program calls three
  functions that EVOLVE realized, and Rattle's verdict on the whole accepted the
  crates that EVOLVE compiled. It was run on a small fixed set of requests, and not
  under load.
- Nobody but the authors has contributed a package.
- The largest library tried has 800 generated packages.
