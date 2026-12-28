mkdir -p "$OUT/one_sort"
printf '(problem\n  (inputs (input Bytes))\n  (yield (rows.each text.fold (rows.rows input)) rows.Rows)\n  (promise total))\n' > "$OUT/one_sort/apart"
printf '(problem\n  (inputs (a Bytes) (b Bytes))\n  (yield (text.join a b) Bytes)\n  (promise total))\n' > "$OUT/one_sort/alike"
for which in apart alike; do
  printf '%s: swap is offered %s times\n' "$which" "$(printf '(ask offers (yield))\n' | "$EVOLVE" session -p "$OUT/one_sort/$which" | grep -c '(rewrite algebra.swap ')"
done
printf '(do (rewrite (yield) algebra.swap 0 forth%s))\n' '' ' (A Bytes)' ' (A rows.Rows)' ' (A (fn Bytes Bytes))' | "$EVOLVE" session -p "$OUT/one_sort/apart"
rm -r "$OUT/one_sort"
