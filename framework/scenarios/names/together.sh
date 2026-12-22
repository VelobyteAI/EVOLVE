here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
printf '(problem (inputs (input Bytes)) (yield (text.fold input) Bytes))\n' > "$OUT/together"
"$EVOLVE" realize -p "$here/problem" twin "$OUT/twin_a" > "$OUT/a" 2>&1 &
"$EVOLVE" realize -p "$OUT/together" twin "$OUT/twin_b" > "$OUT/b" 2>&1 &
wait
tail -n 1 "$OUT/a"
tail -n 1 "$OUT/b"
printf 'Ab' | "$EVOLVE" run "$OUT/twin_b" twin
