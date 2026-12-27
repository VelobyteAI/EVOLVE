export EVOLVE_ENGINES="$OUT/engines"
rm -rf "$OUT/engines" "$OUT/first" "$OUT/second"
EVOLVE_HOME="$OUT/first" "$EVOLVE" build 2>&1 > /dev/null
ls "$OUT/engines" | wc -l
EVOLVE_HOME="$OUT/second" "$EVOLVE" build 2>&1 > /dev/null
made() { stat -c %Y "$(EVOLVE_HOME="$OUT/$1" "$EVOLVE" artifacts evolve)/evolve.theorem"; }
first="$(made first)" second="$(made second)"
[ -n "$first" ] && [ "$first" = "$second" ] && printf 'the engine was taken over\n'
rm -rf "$OUT/engines" "$OUT/first" "$OUT/second"
