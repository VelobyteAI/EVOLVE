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
step --unlinked realize -p problem -l fused.log operated "$OUT/part"
[ ! -e "$OUT/part/record" ] && [ ! -e "$OUT/part/operated.run" ] && printf 'no record and no program\n\n'
step rebuild "$OUT/part" "$OUT/partly"
step run "$OUT/part" operated
step --unlinked check
step activate "$OUT/plain" operated here
step activate "$OUT/fused" operated here
step live here
step revoke text_fused.fuse
step run "$OUT/fused" operated
step live here
step realize -p problem -l fused.log operated "$OUT/refused"
step rebuild "$OUT/fused" "$OUT/twice"
step adopt "$OUT/fused"
step rollback here
step live here
step revoke text.fold_loop
step live here
step activate "$OUT/plain" operated here
step restore text.fold_loop
step restore text_fused.fuse
step activate "$OUT/plain" operated there
step activate "$OUT/fused" operated there
step activate "$OUT/fused" operated there
step revoke text_fused.fuse
step rollback there
step restore text_fused.fuse
step revoke text.fold
step revoke text.nosuch
step run "$OUT/fused" operated
printf x >> "$OUT/fused/problem"
step run "$OUT/fused" operated
step pin -p ../bodies/problem -l ../bodies/fused.log "$OUT/pinned"
cut -d" " -f2 "$OUT/pinned/packages"
step recall "$OUT/pinned"
step pin -p problem -l fused.log "$OUT/single"
step recall "$OUT/single"
