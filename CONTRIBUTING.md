# Contribute an implementation

Start from the latest protected base and submit one new package under
`library/implementations/<key>/`. Pick a new key of up to 64 ASCII letters,
digits, dots, hyphens or underscores, starting with a letter or digit.
Avoid consecutive dots and a trailing dot. A key names a source package.
Use the registry's content identities to select a verified result.

## Choose a caller

The protected [policy](framework/ci/policy.json) pairs caller contracts with
controlled workloads. You can choose a workload for which your implementation
is useful. The verifier selects the law, toolchain, permissions, objective and
benchmark from the protected base.

| Workload | Caller | Example of a contribution |
| --- | --- | --- |
| `registry-bind-v1` | [Registry](framework/registry/specs/Wire.antt) | Read immutable keys with fewer allocations |
| `stream-lookup-conditional-v1` | [Archive lookup](library/specs/SessionBody.antt) | Scan an encoded archive without materializing its contents |

To target the registry, put the following in the package's `manifest.json`.

```json
{"workload":"registry-bind-v1"}
```

Omitting the manifest selects the archive lookup workload. Keep the manifest
separate from the code. It supplies no compiler flags, credentials, performance
numbers or proof authority.

## Supply Rattle code and AnTT proof

Use one of the following forms.

- **Complete implementation** — Supply `src/lib.rt` and `proofs/Lib.antt`.
  Export `process_stream` with the [caller's signature](framework/connector/README.md).
  Add flat helper modules and private specifications where needed. The protected
  connector requires the original observation law, the original input domain,
  termination of the computation and its effect bound.
- **Module change** — Leave out `src/lib.rt`. Supply the changed implementation
  modules and corresponding proofs at their existing relative paths under
  `src/` and `proofs/`. The verifier assembles a fresh copy. For example, a
  revision of `framework/registry/src/wire.rt` belongs at
  `library/implementations/<key>/src/wire.rt` with its proofs beside it.
  Keep the protected law and all existing packages intact.

Use ordinary non-executable files, one directory level below the package for
modules, and comment-free source. Leave tests, generated binaries, build
instructions, local traces and credentials out of a package.

## Verify before opening a PR

Use a trusted checkout of the base with the candidate commit available
locally. Replace `PROPOSAL` with that commit or branch.

```sh
./evolve preflight HEAD "$PROPOSAL"
./evolve admit "$STORE" HEAD "$PROPOSAL"
```

The fast check evaluates the complete Git change. The full check builds
both programs and checks their linked verdicts. The harness compares all
output bytes on the same input with equal warmup and three paired timings.
The current [speed rule](framework/objective/specs/Wire.antt) requires every
candidate time to beat every baseline time and a median time at least 5%
lower. That rule measures improvement on the declared workload only.
Missing evidence, an unchanged binary, noise across the two ranges or a
timeout prevents qualification.

Only additions in one package use this path. A malformed package stays
blocked. Changes to existing implementations, code outside a package,
new caller policies and shared contracts need maintainer review. Submit
such work separately from a new implementation. The current implementation
gate requires executable source. A theorem alone cannot use this speed gate.

Contributions use [Apache 2.0](LICENSE.md). No additional contributor
agreement, account with Velobyte or measurement upload is required.
