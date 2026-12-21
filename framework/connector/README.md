# Link a Rattle implementation

Build from the repository root using an existing SDK, the pinned upstream
source archive and a fresh output directory.

```sh
bash framework/entry/build.sh "$RATTLE_SDK" "$RATTLE_SOURCE" "$OUT" "$KEY"
```

This links the package under `library/implementations/$KEY/`. Its crate root
`src/lib.rt` exports a procedure with this contract.

```rattle
pub fn process_stream(input: &[u8]) -> (Vec<u8>, u8)
    ensures processed { Processed input.now result.0 result.1 }
    spec { λ run. total (λ _ _. IsWithin allocations) requires run ensures }
```

Put the proof root in `proofs/Lib.antt`. The implementation can import the
checked baseline or use its own algorithm. The protected connector requires
the caller's original predicate on every byte slice, including empty and
malformed inputs. It requires the procedure to finish under the declared
allocation model. The protected entry point owns standard input and output.

The package, connector, caller and dependencies contribute their actual bodies
and theorems to the linked Rattle verdict. Building a package grants no
publication or deployment rights.
