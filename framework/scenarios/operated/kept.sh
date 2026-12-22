here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" admit order > /dev/null
rm -f "$OUT/proofs"
"$EVOLVE" keep "$OUT/proofs" | sed 's/[0-9][0-9]*/N/'
cp -R "$(dirname "$EVOLVE")" "$OUT/moved"
export EVOLVE_HOME="$OUT/moved_home"
"$OUT/moved/evolve" kept "$OUT/proofs" | sed 's/[0-9][0-9]*/N/'
before="$(cat "$EVOLVE_HOME/stamps/order")"
"$OUT/moved/evolve" admit order | tail -n 1
[ "$(cat "$EVOLVE_HOME/stamps/order")" = "$before" ] && printf 'the proof was taken over\n'
sed -i 's/^at_least .*/at_least = refl/' "$OUT/moved/library/order/specs/Lib.antt"
"$OUT/moved/evolve" admit order 2>&1 | tail -n 1
"$OUT/moved/evolve" kept "$OUT/proofs"
rm -rf "$OUT/moved" "$OUT/moved_home"
