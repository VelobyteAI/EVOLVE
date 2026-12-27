here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
mkdir -p "$OUT/retired/capped_once"
printf '(problem\n  (inputs (input Bytes))\n  (params (r Bytes))\n  (yield r Bytes)\n  (ensure (text_facts.Tight result)))\n' > "$OUT/retired.problem"
"$EVOLVE" ask -p "$OUT/retired.problem" 'parts 2'
"$EVOLVE" -L "$here/../restructured/library" ask -p "$OUT/retired.problem" 'parts 2'
printf '(problem\n  (inputs (input Bytes))\n  (params (n Nat))\n  (yield n Nat)\n  (ensure (capped.Cap result)))\n' > "$OUT/retired.problem"
printf '(package capped_once\n  (use capped)\n  (recast three capped.cap_3 () (capped.cap_any)))\n' > "$OUT/retired/capped_once/package.evolve"
"$EVOLVE" -L "$OUT/retired" -L "$here/../ranged/library" ask -p "$OUT/retired.problem" 'parts 2'
rm -rf "$OUT/retired" "$OUT/retired.problem"
