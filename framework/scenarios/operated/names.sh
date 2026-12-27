here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/partners/library"
printf '(problem\n  (inputs (d Bytes))\n  (yield (text.join (text.fold d) (text.fold d)) Bytes))\n' > "$OUT/named"
first='(do (rewrite (yield 01) partners.stands 0 forth))'
again='(do (rewrite (yield 1) partners.stands 0 forth))'
said="$(printf '%s\n' "$first" "$again" | "$EVOLVE" -L "$here" session -p "$OUT/named" | grep '^(refused')"
printf '%s\n' "$said"
step="${said#*(as }"
printf '%s\n' "$first" "(do ${step%))})" '(ask check)' | "$EVOLVE" -L "$here" session -p "$OUT/named" | grep -o '(params .*'
rm -f "$OUT/named"
