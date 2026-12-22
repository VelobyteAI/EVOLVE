here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
for name in plain finder_in_place chosen evolve text; do
  "$EVOLVE" realize -p "$here/problem" "$name" "$OUT/names_$name" 2>&1 | tail -n 1
done
