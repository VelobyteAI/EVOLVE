# Verify a release

## Choose a check

Run `make lint` before setting up compilers. For a [library proposal](../CONTRIBUTING.md), [preflight the batch](#check-a-library-change) against a clean checkout and use a previously approved proof kit for formal verification. Rebuild the server wheel when producing a framework release.

## Reuse a proof kit

Use a trusted Linux x86-64 installation with the pinned Lean version in `lean-toolchain`. Set `EVOLVE_KIT_DIR` to a read-only kit and `EVOLVE_KIT_ID` to its independently approved `sha256:` digest. From the checkout root, use Bash to validate the kit and load the checker environment.

```sh
set -euo pipefail
export PYTHONPATH="$PWD/framework"
export RUNNER_TEMP="$(mktemp -d)"
export GITHUB_ENV="$RUNNER_TEMP/kit.env"
bash framework/tools/ci-native.sh
set -a
. "$GITHUB_ENV"
set +a
```

For CI and the admission scenario install Bubblewrap 0.9 or newer, util-linux, Git and system Python 3.11 or newer on Linux with unprivileged user namespaces. The isolated checker uses a standalone Lean installation on `PATH`. See [automatic admission](merging.md) for the runner requirements.

The kit binds the native sources, compiler, SDK, controller and matcher. Reuse saves compiler and controller build time. EVOLVE still checks each new proposal against its actual base. A changed source or executable needs a new approved kit. The checker accepts only the reviewed compiler stages and switches. It generates each candidate in a fresh workspace with an empty home directory and no prior candidate proof outputs. The final verdict uses one code generation thread to bound virtual memory.

## Build a server wheel

Use a clean, trusted Linux x86-64 build host with AVX2, Python 3.11 or newer, Python development headers, setuptools, wheel, rustc, Rustup, Git, GCC, curl and zstd. The [native build](../framework/native/rattle/README.md) pins the Rattle, AnTT, x86 model and Bazel inputs. Use the version of Lean in `lean-toolchain`. Install the extras used by the integration checks in an isolated build environment. Start from the repository root with a new output directory. The example downloads the pinned compiler. When reusing an approved kit, skip the download and archive variable.

```sh
set -euo pipefail
make lint
python3 -m pip install '.[integration,models,search]'
export RUNNER_TEMP="$(mktemp -d)"
export GITHUB_ENV="$RUNNER_TEMP/kit.env" GITHUB_PATH="$RUNNER_TEMP/paths"
export PYTHONPATH="$PWD/framework"
gh release download rattle-3237c1496bb7-linux-x86_64 --repo VelobyteAI/EVOLVE \
  --pattern rattle-x86_64-linux.zst --dir "$RUNNER_TEMP"
export EVOLVE_RATTLE_ARCHIVE="$RUNNER_TEMP/rattle-x86_64-linux.zst"
bash framework/tools/ci-native.sh
bash framework/tools/lean.sh
set -a
. "$GITHUB_ENV"
set +a
export PATH="$(cat "$GITHUB_PATH"):$PATH"
make verify
python3 -m pip wheel --no-deps --wheel-dir "$RUNNER_TEMP/wheels" .
python3 -m tools.server_wheel "$RUNNER_TEMP/wheels/"*.whl --out dist \
  --kit "$(dirname "$EVOLVE_PROOF_CONTROLLER")" --expected "$EVOLVE_PROOF_KIT_ID"
sha256sum dist/*.whl
```

The download requires GitHub CLI read access to the [compiler release](https://github.com/VelobyteAI/EVOLVE/releases/tag/rattle-3237c1496bb7-linux-x86_64). The build checks the compressed bytes, the pinned upstream source and the executable before use. For offline staging, set `EVOLVE_RATTLE_SOURCE` to the same upstream archive. To bootstrap the compiler locally from source, omit the download and unset `EVOLVE_RATTLE_ARCHIVE`. CI requires the pinned binary or a previously approved kit. Each job still checks the proposed EVOLVE programs.

The platform wheel includes the native event recorder. The server wheel also includes the verified controller and proof kit manifest. Keep the two separate even though they share a filename. Verify the distributed artifact against a trusted release checksum. The server uses its bundled controller or the operator's pinned `controller` and `controller_id`. A changed executable stops activation.

## Check a library change

Use an unmodified base catalogue. Set `BATCH` to a separate folder of new files created by `evolve package`. The preflight needs only the CLI. For the second command initialize the [proof environment](#reuse-a-proof-kit) and use a fresh output directory.

```sh
PYTHONPATH=framework python3 -m evolve --packages library check --admission "$BATCH"/*.json
python3 -m evolve --packages library check --admission --formal --reference-test \
  --proof-out "$RUNNER_TEMP/evidence" "$BATCH"/*.json > "$RUNNER_TEMP/check.json"
```

Keep `check.json` alongside the evidence directory. `evidence/receipt.json` identifies the parent snapshot, candidate identities, constructive gains, checked obligations and compiler artifacts. `check.json` also records the reference exercise. A Rattle program build uses `EVOLVE_RATTLE_SDK` and `EVOLVE_RATTLE_SDK_ID` from the approved kit. The `evidence/Binding*` files carry the generated native checks and verdicts. When the batch uses a decision program, `evidence/rattle/` also holds its generated source, AnTT proof, executable and program manifest. To run selected programs, set `programs` to the approved bundle directory and `programs_id` to the approved digest of `programs.json` in `[engine]`. Build the entire reachable set for the chosen deployment. The combined proof and reference command executes these same bytes. Inspect `reference.programs.by_program` for each program’s witness and serving execution counts. A positive batch total cannot authorize an unexercised program.

## Inspect a proposed addition

Run these commands from a separate trusted checkout. `REPO` identifies a local Git repository containing both objects. `BASE_SHA` and `HEAD_SHA` are full object IDs for the protected base and proposed candidate. For a CI comparison use the actual proposed merge tree.

```sh
PYTHONPATH=framework python3 -m evolve.gate --repo "$REPO" \
  --base "$BASE_SHA" --candidate "$HEAD_SHA" --preflight
PYTHONPATH=framework python3 -m evolve.gate --repo "$REPO" \
  --base "$BASE_SHA" --candidate "$HEAD_SHA" --reference-test
```

The checker compares Git objects before admitting a bounded set of regular, non-executable, canonical declarations. Automatic admission is limited to 32 new objects, 64 KiB per package, 256 KiB per batch and a catalogue of at most 262,144 objects and 256 MiB. A package can expand to at most 32 calls. Work, proof and search limits are checked independently. A rejected point, unresolved novelty or exhausted budget cannot produce a publication receipt.

## Interpret a receipt

The serving relation quantifies over the callable supplied by the deployment. It describes an observation at a valid starting state and its preservation at successor states. Every admitted continuation must establish the next precondition and decrease a well-founded remaining-work measure. Composition requires producer guarantees to imply the actual consumer's premises. A concrete binding includes a target version, observations, request state and resource limits.

| Evidence | Statement to inspect |
| --- | --- |
| `composition/src/lib.rt` and AnTT invariants | Preservation by induction over any supplied continuation satisfying its local law, composition of adjacent programs, and checks on the actual returned payload, stop positions, generation, progress, bounds and freshness flags. Both native verdicts request whole-program compilation with fallback disabled. |
| `policy/src/lib.rt` | Predicates on grants, admissions, tickets, migration, memory yield and readiness. The runtime uses a controller reply before committing a successful step. |
| Generated program source and AnTT proof | The selected algorithm is total on the permitted arguments, stays inside the primitive’s declared work budget or destination rank bound, respects any singleton conditions on its witnesses and satisfies the submitted examples. |
| [`Context.end_to_end`](../framework/evolve/formal/Context.lean) | Given a valid start, positive work, progress, a checked composition and a simulation of a deterministic reference, every run has the same ordered observations, effects and projected final state. The trace is nonempty and bounded by the initial work. For a nondeterministic reference, `Context.realize` proves trace inclusion. |
| `Serving.lean` and `Trace.lean` | Token transitions, progress and agreement of committed events with the supplied callable. |
| [Rattle composition rule](../framework/evolve/formal/composition.py) | A producer’s postcondition must establish the next precondition through the opaque intermediate. A commit carries successor state, visible output and effects and strictly decreases remaining work. |
| Generated `Binding*.rt` and AnTT verdicts | Parameter domains, prerequisites, guards, specialization maps, visible controls and concrete witnesses. Admission also checks applicable contribution limits, fresh points, class joins and structural gains. EVOLVE executes each machine verdict and records its symbol map, source, proof and binary. |
| Generated `Selection*.rt` and AnTT verdicts | The chosen installation satisfies the registered component domains and prerequisites at each bound scope. |
| Generated Lean bindings and gains | The selected symbolic parameter domains, implication of prerequisites, specialization maps, permitted equalities, constructive gains and preservation of prior entries. |
| Reference execution and integration reports | Actual calls, selected artifacts, exercised conditions, output comparisons and resource measurements for the tested inputs. |

Use `--install DIRECTORY --require-library-proof` to retain the library evidence and the installation witness. The witness binds the selected plan, nested component choices, primitive controls, facts, program order, lock coordinates, program binaries and execution identity. Restore with `--restore ID`, the same installation directory and `--require-library-proof`. EVOLVE reconstructs the binding from the deployment and checks it against the saved proof. Preserve the trusted installation ID separately.

Trust the supplied model only under its declared semantics, numerical policy, state representation and completion guarantees. Record the provider, weights, frontend and hardware alongside the controller, proof bundle and installation digest. A receipt applies to those recorded statements and assumptions. Scope changes require new checks. Consult the [Rattle threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) and [upstream use guidance](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md) when assessing deployment risk. Keep operator qualification, customer data and performance reports outside source control.
