#!/usr/bin/env bash
# CI only. Do not modify the developer's Lean installation or login profile.
set -euo pipefail
: "${RUNNER_TEMP:?requires CI temporary storage}"
: "${GITHUB_PATH:?requires a CI path file}"
cd "$RUNNER_TEMP"
url=https://github.com/leanprover/lean4/releases/download/v4.19.0/lean-4.19.0-linux.tar.zst
curl -fsSL --retry 3 "$url" -o lean.tar.zst
echo '6fe3ce97a58f44e2b3567d455b994eacec5bfe9ae7774f2a573444480ba813fe  lean.tar.zst' | sha256sum -c -
tar --zstd -xf lean.tar.zst
echo "$RUNNER_TEMP/lean-4.19.0-linux/bin" >> "$GITHUB_PATH"
