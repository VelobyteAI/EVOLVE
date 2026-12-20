# Verify a release

## Build a server wheel

Use a clean, trusted Linux x86-64 build host with AVX2, Python 3.11 or newer, setuptools, wheel, rustc, Rustup, Git, GCC, curl and zstd. The [native build](../framework/native/rattle/README.md) pins the Rattle, AnTT, x86 model and Bazel inputs. Use the version of Lean in `lean-toolchain`. Install the model, Egglog and HTTP extras for those integration checks. Run the following from the repository root in an isolated build environment.

```sh
make lint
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
python3 -m pip wheel --no-deps --wheel-dir "$RUNNER_TEMP/portable" .
python3 -m tools.server_wheel "$RUNNER_TEMP/portable/"*.whl --out dist \
  --kit "$(dirname "$EVOLVE_PROOF_CONTROLLER")" --expected "$EVOLVE_PROOF_KIT_ID"
sha256sum dist/*.whl
```

The download requires GitHub CLI read access to the [compiler release](https://github.com/VelobyteAI/EVOLVE/releases/tag/rattle-3237c1496bb7-linux-x86_64). The build checks the compressed bytes, the pinned upstream source and the executable before use. For offline staging, set `EVOLVE_RATTLE_SOURCE` to the same upstream archive. To bootstrap the compiler locally from source, omit the download and unset `EVOLVE_RATTLE_ARCHIVE`. CI requires the pinned binary or a previously approved kit. Each job still checks the proposed EVOLVE programs.

To reuse an approved installation set both `EVOLVE_KIT_DIR` and `EVOLVE_KIT_ID` before running the native build script. Check the pinned manifest and executable identities, keep build inputs read-only, and preserve independent approval of the kit digest. A consumer must verify the distributed wheel against a trusted release checksum. The server uses its bundled controller or the operator's pinned `controller` and `controller_id`. A changed executable stops activation.

## Check a library change

Use a clean base catalogue and stage candidate packages separately. Verify the source policy before spending time on proofs.

```sh
evolve check --admission proposal/*.json
evolve check --admission --formal --reference-test --proof-out evidence proposal/*.json
```

The admission record names the parent snapshot, candidate identities, constructive gains, checked obligations, compiler identities when used, and the reference exercise. A Rattle program build uses `EVOLVE_RATTLE_SDK` and `EVOLVE_RATTLE_SDK_ID` from the approved kit. The generated source, AnTT obligations, compiler verdict and program manifest are retained under `evidence/rattle`. To run selected programs, set `programs` to the approved bundle directory and `programs_id` to the approved digest of `programs.json` in `[engine]`. Build the entire reachable set for the chosen deployment. The combined proof and reference command executes these same bytes. Inspect `reference.programs.by_program` for each program’s witness and serving execution counts. A positive batch total cannot authorize an unexercised program.

## Inspect a proposed addition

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
| Generated program source and AnTT proof | The chosen algorithm is total on its declared arguments, stays inside its selection bound and satisfies the concrete witnesses. |
| `Serving.lean`, `Trace.lean` and `Context.lean` | The mathematical transition and trace properties, compatibility under substitution, shared contexts and hierarchical composition. |
| Generated `Binding*.rt` and AnTT verdicts | Rattle proves the generated parameter implications and component domains, guards, specialization maps, visible controls and concrete witnesses. For admissions it checks the contribution limits, separation of the proposed point from covered prior domains, the partition for a class join and the claimed structural changes that apply. The checker executes each machine verdict. It records the exact symbol mapping, source, proof and binary for each group of identities. |
| Generated Lean bindings and gains | The selected symbolic parameter domains, implication of prerequisites, specialization maps, permitted equalities, constructive gains and preservation of prior entries. |
| Reference execution and integration reports | Actual calls, selected artifacts, exercised conditions, output comparisons and resource measurements for the tested inputs. |

Trust the supplied model only under its declared semantics, numerical policy, state representation and completion guarantees. Record the provider, weights, frontend and hardware alongside the controller, proof bundle and installation digest. A receipt applies to those recorded statements and assumptions. Scope changes require new checks. Consult the [Rattle threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) and [upstream use guidance](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/README.md) when assessing deployment risk. Keep operator qualification, customer data and performance reports outside source control.
