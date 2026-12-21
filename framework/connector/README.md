# Link a Rattle implementation

The caller supplies the mathematical law and an initial implementation.
Build from a trusted checkout on Linux x86-64. For a caller named `example`,
place the law in `example/specs/Wire.antt`, export it through
`example/specs/Lib.antt` and implement `process_stream` in `example/src/lib.rt`.
Use the Rattle crate layout for the proof root and helper modules.
The registry is a [working caller](../registry/src/lib.rt).

```rattle
pub fn process_stream(input: &[u8]) -> (Vec<u8>, u8)
    ensures processed { Processed input.now result.0 result.1 }
    spec { λ run. total (λ _ _. IsWithin allocations) requires run ensures }
```

The connector requires the original `Processed` relation over all inputs,
including malformed data. The computational procedure must finish under the
Rattle allocation model. The protected entry owns standard input and output.
Its guarantee covers the permitted call trace and the result on return.
The host must supply finite input and enforce I/O deadlines.

## Build and compare

Use a fresh output directory for each build. The source argument is the
archive of the pinned upstream Rattle revision.

```sh
driver=framework/entry/build.sh
bash "$driver" --caller example "$EVOLVE_SDK_DIR" "$EVOLVE_RATTLE_SOURCE" "$OUT/base"
bash "$driver" --caller example --candidate "$PACKAGE" \
  "$EVOLVE_SDK_DIR" "$EVOLVE_RATTLE_SOURCE" "$OUT/new"
```

A complete replacement supplies `src/lib.rt` and `proofs/Lib.antt` as a separate
crate. It may include private specifications. The caller still determines
the law. A smaller change can instead supply the implementation modules and
proofs it replaces at their original relative paths, leaving out `src/lib.rt`.
The build assembles them in a fresh workspace. Keep protected laws in the
caller's specification modules. Keep metadata outside the compiler input.

The two builds produce separate executables named `evolve`, with manifests
for the source, proof artifacts and exact compiler invocations. Each executable
comes from a whole-program Rattle verdict including the connector, the entry
point and the actual selected implementation. Neither build changes a running
program. For the archive lookup example use the [lookup build](../entry/README.md).
