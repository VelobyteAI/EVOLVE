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
cat > "$OUT/long.problem" << 'EOF'
(problem
  (inputs (m machine.Machine) (start Nat) (input Bytes))
  (assume (machine.Small m) (lt start 10))
  (yield (trials.tried (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) (counters.chain (counters.delay 8) (counters.chain (trials.sized input) (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) m)))))))))))))))) input) Nat)
  (promise total))
EOF
cat > "$OUT/long.log" << 'EOF'
(log
  (state (machine.Small (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) m))))))
  (state (machine.Small (counters.chain (trials.sized input) (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) m))))))))))
  (state (machine.Small (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) (counters.chain (counters.delay 8) (counters.chain (trials.sized input) (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) m))))))))))))))
  (state (machine.Small (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) (counters.chain (counters.delay 8) (counters.chain (trials.sized input) (counters.chain (counters.delay start) (counters.chain (counters.delay 5) (counters.chain (counters.delay 4) (counters.chain (counters.delay start) (counters.chain (counters.delay 2) (counters.chain (counters.delay 1) (counters.chain (counters.delay start) m)))))))))))))))))))
EOF
"$EVOLVE" -L "$here/library" realize -p "$OUT/long.problem" -l "$OUT/long.log" consumed_long "$OUT/consumed_long"
sed -n '/^ghost/,$p' "$OUT/consumed_long/crates/consumed_long/src/lib.rt"
