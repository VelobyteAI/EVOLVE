here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
rm -rf "$OUT/unsettled"
bash "$here/rest.sh" "$OUT/unsettled" > /dev/null
case="$OUT/unsettled/map_steps/case"
rm -rf "$case"
mkdir -p "$case"
printf '(log (derive (same (text.twice (text.clean input)) (text.clean (text.twice input))) 1 map_steps.exchange 0 forth) (bind out (text.clean (text.twice input))))\n' > "$case/log"
cat > "$case/problem" <<'EOF'
(problem
  (inputs (input Bytes))
  (params (out Bytes))
  (require (same out (text.clean (text.twice input))) (same out (text.twice (text.clean input))))
  (yield out Bytes)
  (ensure (text_facts.Low result) (text_facts.Tight result))
  (promise total))
EOF
"$EVOLVE" -L "$OUT/unsettled" case map_steps || true
tr '\n' ' ' < "$case/problem" > "$case/line"
mv "$case/line" "$case/problem"
"$EVOLVE" -L "$OUT/unsettled" case map_steps || true
printf '(problem (inputs (input Bytes)) (params (out (fn Bytes Bytes))) (require (join_maps.Joins out)) (yield (out input) Bytes) (promise total))\n' > "$case/problem"
sed -i 's/(bind out .*/(bind out text.fold))/' "$case/log"
"$EVOLVE" -L "$OUT/unsettled" case map_steps || true
sed -i 's/(params (/(params\t(/; s/$/\r/' "$case/problem"
"$EVOLVE" -L "$OUT/unsettled" case map_steps || true
rm -rf "$OUT/unsettled"
