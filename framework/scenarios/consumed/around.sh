here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
cat > "$OUT/around.problem" << 'EOF'
(problem
  (inputs (m machine.Machine) (start Nat) (input Bytes))
  (assume (machine.Small m) (lt start 10))
  (yield (trials.tried (counters.chain (counters.delay start) m) input) Nat)
  (promise total))
EOF
"$EVOLVE" -L "$here/library" realize -p "$OUT/around.problem" consumed_around "$OUT/consumed_around"
sed -n '/^pub fn/,$p' "$OUT/consumed_around/crates/consumed_around/src/lib.rt"
"$EVOLVE" -L "$here/library" rebuild "$OUT/consumed_around" "$OUT/consumed_again"
