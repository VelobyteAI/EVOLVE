here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/twins"
"$EVOLVE" -L "$here/library" admit twins 2>&1 | tail -n 1
"$EVOLVE" -L "$here/library" ask -p "$here/problem" 'offers (yield)' | grep -o '(fact twins.folded [0-9 ]*)'
