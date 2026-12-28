mkdir -p "$OUT/formatted/sound" "$OUT/formatted/broken"
printf '(package sound (use) (mean Sample () Type))\n' > "$OUT/formatted/sound/package.evolve"
printf '(package broken (use) (mean move () Type))\n' > "$OUT/formatted/broken/package.evolve"
for name in sound broken nobody; do
  "$EVOLVE" -L "$OUT/formatted" format "$name" > "$OUT/formatted/out" 2> "$OUT/formatted/err" && got=0 || got=$?
  printf '%s: exit %s, %s lines, said: %s\n' "$name" "$got" "$(grep -c '' "$OUT/formatted/out")" "$(head -n 1 "$OUT/formatted/err")"
  cat "$OUT/formatted/out"
done
rm -r "$OUT/formatted"
