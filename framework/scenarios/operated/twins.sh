here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/twins"
"$EVOLVE" -L "$here/library" admit twins 2>&1 | tail -n 1
"$EVOLVE" -L "$here/library" ask -p "$here/problem" 'offers (yield)' | grep -o '(fact twins.folded [0-9 ]*)'
printf '(problem\n  (inputs (d Bytes))\n  (yield (twins.pad 4 d) Bytes))\n' > "$OUT/numbered"
"$EVOLVE" -L "$here/library" ask -p "$OUT/numbered" 'offers (yield)' | grep -oE '\(about \(yield 01\) [0-9]* \(ask offers \(yield 01\)\)\)|\(fact twins.four .*\)' | sed 's/) [0-9]* (/) N (/'
"$EVOLVE" -L "$here/library" ask -p "$OUT/numbered" 'offers (yield 01)' | grep -o '(fact twins.four [0-9 ]*)'
printf '(problem\n  (inputs)\n  (yield (add 4 4) Nat))\n' > "$OUT/numbered"
"$EVOLVE" -L "$here/library" ask -p "$OUT/numbered" 'class (yield)' | grep -o '(form (add 4 4) (runs [a-z]*))'
rm -f "$OUT/numbered"
"$EVOLVE" -L "$here/library" ask -p "$here/problem" 'offers (yield)' | sed -n '/(rewrite twins.placed 0 forth)/,/(status/p' | grep -oE '\(gives .*\)|\(status [a-z]*\)'
printf '%s\n' '(do (rewrite (yield) twins.placed 0 forth (g text.squeeze)))' '(ask check)' | "$EVOLVE" -L "$here/library" session -p "$here/problem" | grep -o '(proved (twins.Suits .*squeeze))'
conditional="$here/../partners"
stands() { sed -n '/(rewrite partners.stands 0 forth)/,/(status/p' | grep -oE '\(gives .*\)|\(status [a-z]*\)'; }
"$EVOLVE" -L "$conditional/library" ask -p "$conditional/problem" 'offers (yield)' | stands
printf '(ask offers)\n' | "$EVOLVE" -L "$conditional/library" session -p "$conditional/problem" | stands
