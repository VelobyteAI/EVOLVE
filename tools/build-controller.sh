#!/usr/bin/env bash
# Build just the trusted control programs against a previously prepared toolchain.
set -euo pipefail
: "${RATTLE_HOME:?point to the Rattle source tree containing build/rattle}"
rattle=$(realpath "$RATTLE_HOME")
test -x "$rattle/build/rattle"
test -d "$rattle/../antt"
test -d "$rattle/../x86-model"
root=$(cd "$(dirname "$0")/.." && pwd)
build=${BUILD:-"$root/build"}
mkdir -p "$build"
build=$(realpath "$build")
cd "$root/native/rattle"
settings=(--batch)
if [[ -n "${BAZEL_ROOT:-}" ]]; then
    settings+=(--output_user_root="$BAZEL_ROOT")
fi
opts=(--keep_going --override_module="rattle=$rattle" --jobs="${JOBS:-4}")
if [[ -n "${BAZEL_REPOSITORY_CACHE:-}" ]]; then
    opts+=(--repository_cache="$BAZEL_REPOSITORY_CACHE")
fi
if [[ -n "${BAZEL_DISK_CACHE:-}" ]]; then
    opts+=(--disk_cache="$BAZEL_DISK_CACHE")
fi
"${BAZEL:-bazel}" "${settings[@]}" build "${opts[@]}" //:controller //limits //matcher
test -x bazel-bin/controller
install -m 755 bazel-bin/controller "$build/controller"
install -m 755 bazel-bin/matcher/matcher "$build/matcher-rattle"
sha256sum "$build/controller" "$build/matcher-rattle"
