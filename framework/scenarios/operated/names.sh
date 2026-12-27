here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/partners/library"
printf '(problem\n  (inputs (d Bytes))\n  (yield (text.join (text.fold d) (text.fold d)) Bytes))\n' > "$OUT/named"
first='(do (rewrite (yield 01) partners.stands 0 forth))'
again='(do (rewrite (yield 1) partners.stands 0 forth))'
said="$(printf '%s\n' "$first" "$again" | "$EVOLVE" -L "$here" session -p "$OUT/named" | grep '^(refused')"
printf '%s\n' "$said"
step="${said#*(as }"
printf '%s\n' "$first" "(do ${step%))})" '(ask check)' | "$EVOLVE" -L "$here" session -p "$OUT/named" | grep -o '(params .*'
rm -f "$OUT/named"
printf '(problem\n  (inputs (d Bytes))\n  (yield (text.fold d) Bytes))\n' > "$OUT/named"
"$EVOLVE" ask -p "$OUT/named" 'realize final' 2>&1 | tail -n 1
"$EVOLVE" realize -p "$OUT/named" final "$OUT/final" 2>&1 | grep -o 'this-name.*' | tr -d ')'
rm -rf "$OUT/named" "$OUT/final"
