here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
rm -rf "$OUT/required"
bash "$here/rest.sh" "$OUT/required/library" > /dev/null
try() {
  printf '%s\n' "$1"
  printf '(problem (inputs (input Bytes)) (params (out %s)) %s (yield %s Bytes) (promise total))\n' "$2" "$3" "$4" > "$OUT/required/problem"
  "$EVOLVE" -L "$OUT/required/library" --budget 8 ask -p "$OUT/required/problem" candidates 2 2>&1 | grep -E 'stopped|\(log|error|^evolve' | head -n 6
}
try 'a function with a fact about it' '(fn Bytes Bytes)' '(require (join_maps.Joins out))' '(out input)'
try 'it equals what stands there' Bytes '(require (same out (text.clean (text.twice input))))' out
try 'nothing is asked of it' Bytes '' out
rm -rf "$OUT/required"
