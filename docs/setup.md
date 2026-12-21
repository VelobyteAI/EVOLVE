# Setup and toolchain

The supported target is Linux x86-64-v3. Use Node.js 22, Git, Bash, coreutils,
GNU tar, zstd, jq, a C compiler, rustup and the pinned Rust toolchain from
Rattle's `antt/rust-toolchain.toml`. Graphide verification also uses bubblewrap.
For the YAML lint step install Ruby with YAML or Python 3 with PyYAML.
The baseline uses Rattle revision
`3237c1496bb7566637d2bacf51c67d8c984d4e56`. The SDK archive and the compiler
and source digests are pinned in [install.sh](../framework/toolchain/install.sh).
Keep the upstream licenses and notices with the kit.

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
and cached Cargo dependencies. With an already prepared kit, source the env
file and skip installation. Equivalently supply three absolute paths.

| Variable | Content |
| --- | --- |
| `EVOLVE_SDK_DIR` | SDK directory containing `release.json` and `rattle` |
| `EVOLVE_SOURCE` | Pinned, extracted upstream tree containing `antt` and `rattle` |
| `ANTT` | AnTT binary built from this source with the pinned build settings |
| `EVOLVE_HOME` | Optional private build store, mode 0700. Defaults to `.evolve` in the checkout |
| `TMPDIR` | Private temporary build area |

A maintainer with access to the private kit release can instead set
`EVOLVE_TOOLCHAIN_REPO=VelobyteAI/EVOLVE` and use the same setup command
without the archive variables. This route uses gh, curl and network access.
The upstream source tree and AnTT binary are part of the trusted installation.
The Rattle SDK is checked against its pinned file manifest before compilation.
The host also checks the mounted standard and native proof libraries and
the Rattle CLI inputs against the source digest in
[engine.mjs](../framework/host/engine.mjs).
Use fresh trusted tools and an empty private store when checking an untrusted
snapshot.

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
The rehearsal requires working bubblewrap namespaces. The full local
qualification is independent of the ten-minute hosted admission deadline.
