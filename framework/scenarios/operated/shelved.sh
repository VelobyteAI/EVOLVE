export EVOLVE_ENGINES="$OUT/engines"
rm -rf "$OUT/engines" "$OUT/first" "$OUT/second"
EVOLVE_HOME="$OUT/first" "$EVOLVE" build 2>&1 > /dev/null
ls "$OUT/engines" | wc -l
EVOLVE_HOME="$OUT/second" "$EVOLVE" build 2>&1 > /dev/null
of() { stat -c %y "$OUT/$1"/work/*/evolve/evolve.theorem; }
[ "$(of first)" = "$(of second)" ] && printf 'the engine was taken over\n'
rm -rf "$OUT/engines" "$OUT/first" "$OUT/second"
