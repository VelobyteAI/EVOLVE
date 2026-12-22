# Setup and toolchain

The supported target is Linux x86-64-v3. Use Node.js 22, Git, Bash, coreutils,
GNU tar, zstd, jq and the standard Linux build utilities. Building the
AnTT tools also uses a C compiler, rustup and the pinned Rust toolchain
from Rattle's `antt/rust-toolchain.toml`. The isolated rehearsal and
Graphide verification use bubblewrap with working namespaces. Use Ruby
with YAML, Bun with YAML support or yamllint for workflow lint.
The baseline uses Rattle revision
`3237c1496bb7566637d2bacf51c67d8c984d4e56`. The SDK archive and the compiler
and source digests are pinned in [install.sh](../framework/toolchain/install.sh)
and [pins.sh](../framework/toolchain/pins.sh). Keep the upstream licenses and
notices with the kit.

| Local archive | SHA-256 |
| --- | --- |
| `rattle-sdk-1a4905df3398.tar.zst` | `15c606e0a9786a95e1ca3583ee4d4f238641474352d72218d2d6a04f2368b883` |
| `rattle.tar.gz` | `4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0` |

## Install from local files

```sh
export EVOLVE_SDK_ARCHIVE=/path/to/rattle-sdk-1a4905df3398.tar.zst
export EVOLVE_RATTLE_SOURCE=/path/to/rattle.tar.gz
export CARGO_NET_OFFLINE=true
mkdir -p "$HOME/.local/share"
bash framework/toolchain/setup.sh "$HOME/.local/share/evolve-tools"
source "$HOME/.local/share/evolve-tools/env"
```

The destination must be fresh. Offline setup needs the pinned rustup toolchain
and cached Cargo dependencies. This local route expects a non-CI shell.
With an already prepared kit, source the env file and skip installation.
Equivalently supply the first three absolute paths below.

| Variable | Content |
| --- | --- |
| `EVOLVE_SDK_DIR` | SDK directory containing `release.json` and `rattle` |
| `EVOLVE_SOURCE` | Pinned, extracted upstream tree containing `antt` and `rattle` |
| `ANTT` | AnTT binary built from this source with the pinned build settings |
| `EVOLVE_HOME` | Optional private build store, mode 0700. Defaults to `.evolve` in the working directory of the engine |
| `TMPDIR` | Private temporary build area |

A maintainer with access to the private kit release can instead set
`EVOLVE_TOOLCHAIN_REPO=VelobyteAI/EVOLVE` and use the same setup command
without the archive variables. This route uses gh, curl and network access.
The upstream source tree and AnTT binary are part of the trusted installation.
The Rattle SDK is checked against its pinned file manifest before compilation.
The host also checks the mounted standard and native proof libraries and
the Rattle CLI inputs against the source digest in
[kit.mjs](../framework/host/kit.mjs).
Use fresh trusted tools and an empty private store when checking an untrusted
snapshot.

## Prepared verification runners

For a private runner, provision a reviewed read-only kit at
`/opt/evolve/rattle-3237c1496bb7`. Supply directories `sdk` and `source`
as above, the approved `antt` executable and the pinned `bwrap` executable.
Set `EVOLVE_PREPARED_ANTT_SHA256` to the independently reviewed lowercase
SHA-256 of that installed AnTT binary. The protected setup checks the
digests, SDK membership and mounted sources before writing the job's
environment. The publisher and the PR job each need an isolated runner.
Do not let a candidate write the installed kit or the expected digest.
See [private admission](admission.md) for runner enablement.

If that variable is absent, the private CI setup downloads and verifies the
kit, source and bubblewrap package and builds AnTT. This route additionally
needs gh, curl, dpkg-deb, Cargo dependencies and network access. Verify the
whole elapsed time on the intended runners before enabling publication.

## Verify

```sh
bash framework/ci/lint.sh
node --test tests/control.test.mjs
bash tests/check.sh
```

The integration tests execute real theorem and verdict steps and deliberately
try false proofs and changed bodies. Build output is content-addressed. For
one-off runs use a fresh private `EVOLVE_HOME` under temporary storage.

For the review suite, run `bash tests/qualify.sh`. It includes the structural
checks, all Node test files and the isolated local publication rehearsal.
The full local qualification is independent of the ten-minute hosted admission
deadline. For the additional kernel checks use a trusted `antt-core` from the
same upstream revision. Build it in disposable storage if needed.

```sh
export CARGO_TARGET_DIR="$(mktemp -d)"
(cd "$EVOLVE_SOURCE/antt" && cargo build --release --locked -p antt-core)
export ANTT_CORE="$CARGO_TARGET_DIR/release/antt-core"
bash tests/foundation.sh
```

The build command requires the full upstream source archive. A reduced kit
containing only the imported proof libraries and CLI is sufficient for
ordinary use with prebuilt tools. See the [evidence map](audit.md) for
retaining and rechecking the generated program and worker.
