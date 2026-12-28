mkdir -p "$OUT/brought/library/lifts"
cat > "$OUT/brought/library/lifts/package.evolve" <<'EOF'
(package lifts
  (use)
  (mean Rare () (fn Nat Prop))
  (mean Known () (fn Nat Prop))
  (mean half () (fn Nat Nat))
  (mean Fixed () (fn (fn Nat Prop) (fn (fn Nat Nat) Prop)))
  (mean Follows () (fn (fn Nat Nat) (fn (fn Nat Nat) Prop)))
  (know lifted ((p (fn Nat Prop)) (f (fn Nat Nat)) (g (fn Nat Nat)) (n Nat)) ((Fixed p f) (Follows f g) (p n)) ((p (g n))))
  (know follows () () ((Follows half half)))
  (know one_is_known () () ((Known 1)))
  (know fixes ((n Nat)) ((Known n)) ((Fixed Rare half))))
EOF
claim='(do (state (lifts.Rare (lifts.half (lifts.half 3)))))'
for assumed in '' ' (lifts.Fixed lifts.Rare lifts.half)'; do
  printf '(problem\n  (inputs (n Nat))\n  (assume (lifts.Rare 3)%s)\n  (yield n Nat))\n' "$assumed" > "$OUT/brought/problem"
  printf '%s\n' "$claim" '(do (state (lifts.Fixed lifts.Rare lifts.half)))' "$claim" '(ask audit)' \
    | "$EVOLVE" -L "$OUT/brought/library" session -p "$OUT/brought/problem" | sed -E 's/ \(scanned .*//'
  printf '\n'
done
rm -r "$OUT/brought"
