here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
printf '(problem\n  (inputs (input Bytes))\n  (params (r Bytes))\n  (require (text_facts.Tight r))\n  (yield r Bytes))\n' > "$OUT/retired.problem"
"$EVOLVE" -L "$here/../restructured/library" ask -p "$OUT/retired.problem" 'parts 2'
"$EVOLVE" ask -p "$OUT/retired.problem" 'parts 2'
mkdir -p "$OUT/retired/capped_once"
printf '(package capped_once\n  (use capped)\n  (recast three capped.cap_3 () (capped.cap_any)))\n' > "$OUT/retired/capped_once/package.evolve"
"$EVOLVE" -L "$OUT/retired" -L "$here/../ranged/library" ask -p "$here/../ranged/problem" 'parts 2'
rm -rf "$OUT/retired" "$OUT/retired.problem"
