root="$(dirname "$EVOLVE")"
rm -rf "$OUT/foreign"
mkdir -p "$OUT/foreign"
cp -R "$root/library/rows" "$OUT/foreign/lines_of"
sed -i -e 's/(package rows/(package lines_of/' -e 's/\brows\./lines_of./g' "$OUT/foreign/lines_of/package.evolve"
grep -rl 'Rattle\.rows' "$OUT/foreign/lines_of" | xargs -r sed -i 's/Rattle\.rows\b/Rattle.lines_of/g'
printf '(problem\n  (inputs (input Bytes))\n  (yield (lines_of.rows input) lines_of.Rows)\n  (promise total))\n' > "$OUT/foreign.problem"
"$EVOLVE" -L "$OUT/foreign" realize -p "$OUT/foreign.problem" foreign_none "$OUT/foreign_none"
sed -i -e '0,/^#\[total\]$/s//unsafe extern "C" {\n    #[total]\n    safe fn getppid() -> i32\n        ensures { 3 ≤ 2 };\n}\n\n&/' -e '0,/^    let mut done/s//    let _id = getppid();\n&/' "$OUT/foreign/lines_of/src/lib.rt"
"$EVOLVE" -L "$OUT/foreign" realize -p "$OUT/foreign.problem" foreign_one "$OUT/foreign_one" 2>&1
rm -rf "$OUT/foreign" "$OUT/foreign.problem" "$OUT/foreign_none" "$OUT/foreign_one"
