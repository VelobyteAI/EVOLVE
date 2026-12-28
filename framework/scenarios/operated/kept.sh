here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" admit order > /dev/null
rm -f "$OUT/proofs"
"$EVOLVE" keep "$OUT/proofs" | sed 's/[0-9][0-9]*/N/'
first="${EVOLVE_HOME:-$(dirname "$EVOLVE")/.evolve}"
cp -R "$(dirname "$EVOLVE")" "$OUT/moved"
export EVOLVE_HOME="$OUT/moved_home"
"$OUT/moved/evolve" kept "$OUT/proofs" | sed 's/[0-9][0-9]*/N/'
before="$(cat "$EVOLVE_HOME/stamps/order")"
"$OUT/moved/evolve" admit order | tail -n 1
[ "$(cat "$EVOLVE_HOME/stamps/order")" = "$before" ] && printf 'the proof was taken over\n'
sed -i 's/^at_least .*/at_least = refl/' "$OUT/moved/library/order/specs/Lib.antt"
"$OUT/moved/evolve" admit order 2>&1 | tail -n 1
"$OUT/moved/evolve" kept "$OUT/proofs"
"$OUT/moved/evolve" kept "$OUT/proofs"
"$OUT/moved/evolve" admit order 2>&1 | tail -n 1
rm -f "$OUT/some"
"$OUT/moved/evolve" keep "$OUT/some" order 2>&1 | tail -n 1
EVOLVE_HOME="$first" "$EVOLVE" keep "$OUT/some" order | sed 's/[0-9][0-9]*/N/'
tar -xOf "$OUT/some" small.tar.zst | tar --zstd -tf - | grep -xE 'stamps/(cli|engine|shell|order|order_bound)'
rm -f "$OUT/some"
EVOLVE_HOME="$first" "$EVOLVE" realize -p "$here/problem" -l "$here/fused.log" alone "$OUT/alone" > /dev/null
EVOLVE_HOME="$first" "$EVOLVE" keep "$OUT/some" alone
tar -xOf "$OUT/some" small.tar.zst | tar --zstd -tf - | grep -E '^(stamps/|linked|disclosed|configured)'
rm -rf "$OUT/some" "$OUT/alone"
rm -rf "$OUT/moved" "$OUT/moved_home"
