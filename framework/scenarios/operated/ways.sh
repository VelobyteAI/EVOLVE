general="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/twofold/library"
"$EVOLVE" -L "$general" admit twofold 2>&1 | tail -n 1
asked() { "$EVOLVE" -L "$general" ask -p "$OUT/ways" "$1"; }
both() {
  printf '(problem\n  (inputs (x Bytes) (y Bytes))\n  (assume %s)\n  (yield (text.join x y) Bytes))\n' "$1" > "$OUT/ways"
  offer="$(asked 'offers (yield)' | sed -n '/^  (offer (yield) (fact twofold.joined /,/(status/p')"
  grep -oE '\((finds|status) .*\)' <<< "$offer" | sed '/^(status/s/))$/)/'
  way="$(grep -oE '\(fact twofold.joined [0-9]+ [0-9]+\)' <<< "$offer" | head -n 1)"
  if grep -q "(ways more (ask ways (yield) $way))" <<< "$offer"; then printf 'there are more\n'; fi
  asked "ways (yield) $way"
}
both '(twofold.One x) (twofold.One y) (twofold.Two x) (twofold.Two y)'
both '(twofold.One x) (twofold.One y)'
rm -f "$OUT/ways"
