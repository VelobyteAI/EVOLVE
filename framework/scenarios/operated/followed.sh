here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
mkdir -p "$OUT/followed"
printf '(problem\n  (inputs (n Nat))\n  (yield n Nat))\n' > "$OUT/followed/problem"
printf '(ask everywhere (yield))\n(ask enable (yield) (fact order.at_most 0 0))\n(ask enable (yield) order.at_most 0 1 (a 3))\n(ask enable (yield) (fact order.at_most 0 2))\n' \
  | "$EVOLVE" session -p "$OUT/followed/problem"
for problem in "$here/crossed" "$here/guarded" "$here/bodies" "$OUT/followed"; do
  printf '(ask offers)\n(ask everywhere (yield))\n' | "$EVOLVE" session -p "$problem/problem" > "$OUT/followed/listed"
  {
    sed -nE 's/^  \(offer (\([^()]*\)) (\([^()]*\)).*/(ask enable \1 \2)/p' "$OUT/followed/listed"
    sed -n '/^(everywhere/,$p' "$OUT/followed/listed" | sed -nE 's/^  (\((rewrite|fact) [^()]*\)).*/(ask enable (yield) \1)/p'
  } > "$OUT/followed/asked"
  "$EVOLVE" session -p "$problem/problem" < "$OUT/followed/asked" > "$OUT/followed/said"
  printf '%s of %s listed ways are answered\n' "$(grep -c '^(enable ' "$OUT/followed/said")" "$(wc -l < "$OUT/followed/asked")"
done
rm -r "$OUT/followed"
