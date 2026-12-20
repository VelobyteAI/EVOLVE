#!/usr/bin/env bash
set -euo pipefail
output=$(realpath -m "${1:?supply a fresh SDK output path}")
rattle=$(realpath "${RATTLE_HOME:?set RATTLE_HOME}")
root=$(cd "$(dirname "$0")/.." && pwd)
export PYTHONPATH="$root"
cd "$root/native/rattle"
graph=$(mktemp)
trap 'rm -f "$graph"' EXIT
flags=(--batch)
if [[ -n "${BAZEL_ROOT:-}" ]]; then
    flags+=(--output_user_root="$BAZEL_ROOT")
fi
opts=(--override_module="rattle=$rattle" --jobs="${JOBS:-4}")
if [[ -n "${BAZEL_REPOSITORY_CACHE:-}" ]]; then
    opts+=(--repository_cache="$BAZEL_REPOSITORY_CACHE")
fi
"${BAZEL:-bazel}" "${flags[@]}" build "${opts[@]}" //candidate
"${BAZEL:-bazel}" "${flags[@]}" aquery "${opts[@]}" --output=jsonproto 'mnemonic("Rattle(Theorem|Verdict|Bodies)", //candidate)' > "$graph"
python3 -B -m tools.rattle_sdk "$(realpath bazel-bin/../../..)" "$rattle/build/rattle" "$graph" "$output"
