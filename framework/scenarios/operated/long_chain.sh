mkdir -p "$OUT/chain/links"
cat > "$OUT/chain/links/package.evolve" << 'EOF'
(package links
  (use)
  (mean plus () (fn Nat (fn Nat Nat)))
  (mean times () (fn Nat (fn Nat Nat)))
  (mean turn () (fn Nat Nat))
  (know factor ((a Nat) (b Nat) (c Nat)) () ((same (plus (times a b) (times a c)) (times a (plus b c))))))
EOF
took() {
  local length="$1" at wires="(w0 a)" start
  for ((at = 1; at < length; at++)); do
    if ((at % 4 == 0)); then
      wires+=" (w$at (links.plus (links.times a w$((at - 1))) (links.times a b)))"
    else
      wires+=" (w$at (links.turn w$((at - 1))))"
    fi
  done
  printf '(problem (inputs (a Nat) (b Nat)) (wires %s) (yield w%s Nat))\n' "$wires" "$((length - 1))" > "$OUT/chain/problem"
  printf '%s\n' "$2" > "$OUT/chain/steps"
  start="$(date +%s%N)"
  "$EVOLVE" session -L "$OUT/chain" -p "$OUT/chain/problem" < "$OUT/chain/steps" > /dev/null
  printf '%s\n' "$((($(date +%s%N) - start) / 1000000))"
}
within() {
  [ "$2" -le "$3" ] && printf '%s: within %s ms\n' "$1" "$3" || printf '%s: %s ms, and %s are the limit\n' "$1" "$2" "$3"
}
opened="$(took 400 '(ask state)')"
within 'a step on 400 shared values' "$(($(took 400 '(do (rewrite (w200) links.factor 0 forth))') - opened))" 2000
within 'a plan of 400 shared values' "$(($(took 400 '(ask plan)') - opened))" 6000
rm -r "$OUT/chain"
