here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
mine="$OUT/advised/capped"
rm -rf "$OUT/advised"
mkdir -p "$mine/specs"
cat > "$mine/package.evolve" << 'EOF'
(package capped
  (use)
  (mean Cap () (fn Nat Prop))
  (know cap_3 () () ((Cap 3)))
  (know cap_any ((n Nat)) ((le n 9)) ((Cap n)))
  (know bounds ((n Nat)) ((Cap n)) ((le n 9))))
EOF
cat > "$mine/specs/Lib.antt" << 'EOF'
from RattleGenerated.Prelude use ℕ, ◌≤◌

abbrev pub Cap : ℕ → Type 0
Cap n = n ≤ 9

pub cap_3 : Cap 3
cap_3 = grind

pub cap_any : (n : ℕ) → n ≤ 9 → Cap n
cap_any n small = small

pub bounds : (n : ℕ) → Cap n → n ≤ 9
bounds n small = small
EOF
"$EVOLVE" -L "$OUT/advised" -L "$here/../candidates/library" admit capped plans 2>&1 | grep -E '^(evolve:|\(verified)'
rm -rf "$OUT/advised"
