mkdir -p "$OUT/regrouped/map_factors"
cat > "$OUT/regrouped/map_factors/package.evolve" <<'EOF'
(package map_factors
  (use functions)
  (mean Via ((A Type) (B Type) (C Type)) (fn (fn A B) (fn (fn B C) (fn (fn A C) Prop))))
  (know composed ((f (fn Bytes Bytes)) (g (fn Bytes Bytes))) () ((Via Bytes Bytes Bytes f g (functions.compose g f))))
  (know across ((f (fn Bytes Bytes)) (g (fn Bytes Bytes)) (h (fn Bytes Bytes)) (k (fn Bytes Bytes)) (j (fn Bytes Bytes)))
    ((Via Bytes Bytes Bytes f g h) (Via Bytes Bytes Bytes g k j)) ((same (functions.compose k h) (functions.compose j f)))))
EOF
printf '(problem\n  (inputs (input Bytes))\n  (yield (rows.joined (rows.each (functions.compose text.fold (functions.compose text.squeeze text.twice)) (rows.rows input))) Bytes)\n  (promise total))\n' > "$OUT/regrouped/problem"
offered() { sed -n '/(rewrite map_factors.across 0 forth)/,/(status/p' | sed 's/^ *//'; }
"$EVOLVE" -L "$OUT/regrouped" ask -p "$OUT/regrouped/problem" 'offers (yield 101)' | offered
printf '(ask offers)\n' | "$EVOLVE" -L "$OUT/regrouped" session -p "$OUT/regrouped/problem" | offered | tail -n 1
rm -r "$OUT/regrouped"
