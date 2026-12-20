#!/usr/bin/env bash
set -euo pipefail
: "${RUNNER_TEMP:?CI scratch directory required}"
: "${GITHUB_ENV:?CI environment file required}"
if [[ "${GITHUB_ACTIONS:-}" == "true" && ! -x /usr/bin/bwrap ]]; then
    sudo -n apt-get -o Acquire::Retries=3 update -qq
    sudo -n apt-get -o Acquire::Retries=3 install -y --no-install-recommends bubblewrap
fi
if [[ -n "${EVOLVE_KIT_DIR:-}" || -n "${EVOLVE_KIT_ID:-}" ]]; then
    python3 -m tools.proof_kit "${EVOLVE_KIT_DIR:?Missing proof kit}" --expected "${EVOLVE_KIT_ID:?Missing proof kit digest}"
    exit 0
fi
root=$(mktemp -d "$RUNNER_TEMP/evolve-native.XXXXXXXX")
export BAZEL="$root/bazel"
export BAZEL_ROOT="$root/bazel-output"
export BUILD="$root/native"
export RATTLE_HOME="$root/sources/rattle"
export PATH="$HOME/.cargo/bin:$PATH"
if [[ -z "${EVOLVE_RATTLE_ARCHIVE:-}" ]]; then
    rustup toolchain install nightly-2026-08-15 --profile minimal --target x86_64-unknown-linux-musl
fi
curl -fsSL --retry 3 https://releases.bazel.build/9.3.1/release/bazel-9.3.1-linux-x86_64 -o "$BAZEL"
echo "7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c  $BAZEL" | sha256sum -c -
chmod 500 "$BAZEL"
bash framework/tools/bootstrap-rattle.sh "$root/sources"
bash framework/tools/build-controller.sh
bash framework/tools/export-rattle.sh "$BUILD/sdk"
python3 -m tools.proof_kit "$BUILD" --create
