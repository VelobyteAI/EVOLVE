#!/usr/bin/env bash
set -uo pipefail

cd "$(dirname -- "${BASH_SOURCE[0]}")"
shapes() {
  sed -E "s|$OUT|OUT|g; s/[0-9a-f]{64}/SHA/g"
}

step() {
  printf '> %s\n' "$*" | shapes
  printf 'A b C' | "$EVOLVE" "$@" 2>&1 | shapes
  printf '\n'
}

step realize -p problem operated "$OUT/plain"
step realize -p problem -l fused.log operated "$OUT/fused"
rm -r "$OUT/plain"
step realize -p problem operated "$OUT/plain"
step rebuild "$OUT/fused" "$OUT/again"
step activate "$OUT/plain" operated here
step activate "$OUT/fused" operated here
step live here
step revoke text_fused.fuse
step run "$OUT/fused" operated
step live here
step realize -p problem -l fused.log operated "$OUT/refused"
step rollback here
step live here
step revoke text.fold_loop
step live here
step activate "$OUT/plain" operated here
step restore text.fold_loop
step restore text_fused.fuse
step run "$OUT/fused" operated
printf x >> "$OUT/fused/problem"
step run "$OUT/fused" operated
step pin -p problem -l fused.log "$OUT/pinned"
step recall "$OUT/pinned"
