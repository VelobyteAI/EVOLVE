root="$(dirname "$EVOLVE")"
rm -rf "$OUT/doubled"
mkdir -p "$OUT/doubled/one" "$OUT/doubled/two"
cp -R "$root/library/rows" "$OUT/doubled/one/"
cp -R "$root/library/rows" "$OUT/doubled/two/"
printf '(problem\n  (inputs (input Bytes))\n  (yield (rows.rows input) rows.Rows)\n  (promise total))\n' > "$OUT/doubled/problem"
"$EVOLVE" -L "$OUT/doubled/one" -L "$OUT/doubled/two" ask -p "$OUT/doubled/problem" 'offers (yield)' > "$OUT/doubled/with" 2>&1
"$EVOLVE" ask -p "$OUT/doubled/problem" 'offers (yield)' > "$OUT/doubled/without" 2>&1
cmp "$OUT/doubled/with" "$OUT/doubled/without" && grep -c '^  (offer ' "$OUT/doubled/with"
"$EVOLVE" -L "$OUT/doubled/one" -L "$OUT/doubled/two" admit rows 2>&1 | tail -n 1
printf '\n' >> "$OUT/doubled/two/rows/specs/Lib.antt"
"$EVOLVE" -L "$OUT/doubled/one" -L "$OUT/doubled/two" ask -p "$OUT/doubled/problem" 'offers (yield)' 2>&1 | sed -e "s|$OUT|OUT|g" -e "s|$root|EVOLVE|g"
rm -rf "$OUT/doubled"
