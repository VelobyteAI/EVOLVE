here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/guaranteed/library"
mkdir -p "$OUT/guaranteed"
cp -R "$here/marks" "$here/vouches" "$OUT/guaranteed"
problem="$here/vouches/case/problem"
"$EVOLVE" -L "$OUT/guaranteed" ask -p "$problem" 'standing (log)'
"$EVOLVE" -L "$OUT/guaranteed" case vouches 2>&1 | tail -n 1
rm -r "$OUT/guaranteed/vouches"
"$EVOLVE" -L "$OUT/guaranteed" ask -p "$problem" 'standing (log)'
"$EVOLVE" -L "$here" case repeats 2>&1 | tail -n 1 || true
rm -r "$OUT/guaranteed"
