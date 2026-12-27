here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/twins"
"$EVOLVE" -L "$here/library" admit twins 2>&1 | tail -n 1
"$EVOLVE" -L "$here/library" ask -p "$here/problem" 'offers (yield)' | grep -o '(fact twins.folded [0-9 ]*)'
printf '(problem\n  (inputs (d Bytes))\n  (yield (twins.pad 4 d) Bytes))\n' > "$OUT/numbered"
"$EVOLVE" -L "$here/library" ask -p "$OUT/numbered" 'offers (yield)' | grep -oE '\(about \(yield 01\) [0-9]* \(ask offers \(yield 01\)\)\)|\(fact twins.four .*\)' | sed 's/) [0-9]* (/) N (/'
"$EVOLVE" -L "$here/library" ask -p "$OUT/numbered" 'offers (yield 01)' | grep -o '(fact twins.four [0-9 ]*)'
rm -f "$OUT/numbered"
