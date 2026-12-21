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

**Of every realized function.** `evolve realize` writes a Rattle function that
calls the selected implementations, and a proof that it returns the term of the
problem, or meets the problem's own `ensure` clauses, under the problem's
assumptions. The proof cites the library's statements for each rewrite and each
premise. Rattle checks it.

**Of every realized program.** A problem from bytes to bytes with no assumption
also gets an executable, with a verdict that covers the whole of it:

- It only reads standard input and writes standard output.
- If no call fails, it reads all of the input, and what it writes stands in the
  realized relation to what it read.
- If a call fails, it exits with status 1.
- It has no undefined behavior.

`evolve run` checks the realization against its record before it starts the
executable. The record covers the problem, the selection, the plan, the library
entries, the source of every crate that was proved and the executable. It guards
against drift, and not against someone who can rewrite the record.

## What is not proved

- **That a meaning is the one you want.** `text.clean` means its AnTT definition
  in `library/text/specs`. A proof is about that definition and not about the
  name. Read the `specs/` of what you rely on.
- **That a program ends or stays within memory.** A contract holds if the function
  returns. A realized program may stop on an overflow of the stack or the heap, or
  never end. No package has yet been asked to promise more.
- **That a program is fast.** The engine ranks nothing and measures nothing.
- **That the engine found everything.** `unproved` means that no derivation was
  found within the depth of the request. It never means that none exists.
- **That a realized contract says what the problem said.** The engine writes the
  contract from the problem. Rattle proves the contract that was written, and it
  is in `OUT/crates/NAME/src/lib.rt` to read. Parsing, printing and emission have
  no proofs of their own.

## What is trusted

| Part | What a fault there could do |
| --- | --- |
| Rattle and AnTT at the pinned release, every file of which is checked against the pinned manifest before a build, and all that [their threat model](https://github.com/anthropics/rattle) trusts | Accept a false proof, or build a program other than the one proved |
| `evolve` and `framework/toolchain/rattle.sh`, which choose what Rattle is given and decide that a step passed | Report a package or a program as verified when a step was skipped |
| `framework/filter`, whose statement says what reading and writing a stream means | Make the claim about a program's output mean less than it reads |
| The engine, for what it alone decides: whether an entry is canonical, whether a contribution is new, the order and names of crates | Send a contribution down the wrong lane. It cannot make a statement true |
| `framework/admission/admit.sh`, the workflow that calls it, the runner and GitHub | Merge something other than what was verified |

Rattle's authors say that it has had no security audit and should not verify code
from an adversary. The machine lane runs the prover on a contribution in a
sandbox with no network, no credentials and a read-only view of the checkout, so
a contribution that broke the prover could forge its own verdict and nothing
else. Keep the machine lane to contributors you would let open a pull request.

## What the engine does not do yet

- **It reasons with equations only at sites.** A premise is derived from the
  library's statements by matching, to the depth of the request, with arithmetic
  on closed numbers. It is not derived up to the library's equations, so a fact
  known of `f x` is not known of an equal `g x` until a statement says so, or the
  step that needs it is taken before the rewrite.
- **It does not check sorts.** An entry that applies a function to the wrong sort
  is refused by AnTT at admission, with AnTT's message.
- **A program is a pure function.** Its inputs and its result are values. Input
  and output happen only in the adapter around a realized program. State that
  outlives a call, effects in the middle of a program and ownership of resources
  have no form in the library yet.
- **It runs only first-order values.** An implementation takes and returns
  numbers, byte strings and a package's own Rattle types. A binder of function
  sort can appear in knowledge, as in `algebra.swap`, and not as an
  implementation's argument.
- **Only a problem with one input of bytes, a result of bytes and no assumption
  becomes an executable.** Every other problem is realized as a proved function.
- **A second implementation of a term waits for review.** Nothing measures an
  implementation, so the machine lane cannot tell an improvement from a copy.
- **A default can move.** A step that leaves a binder open takes the first value
  the library offers, in the order of the library. `ask state` shows what was
  taken. Write the value into the step to keep it.
- **The novelty check is bounded.** It follows the library's rewrites through at
  most `--forms` forms of a term. A restatement further away than that counts as
  new.

## What has not been exercised

- The admission workflow has not run on GitHub. Its script has run against a
  local Git remote with a stand-in for GitHub's merge call, on the development
  machine and on the Graphide runner, including a base that moved during
  verification. The trigger, the real merge call and the branch protection it
  relies on are untried, and the protection has not been inspected.
- Nothing has been realized from a library of more than a dozen packages, so the
  engine's speed on a large library is unknown.

`verify` has run on the Graphide runner: it fetched the toolchain, started the
sandbox, verified every package, replayed every scenario and ran the admission
trial in under four minutes.
