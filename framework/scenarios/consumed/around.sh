here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" -L "$here/library" realize -p "$here/around.problem" consumed_around "$OUT/consumed_around"
sed -n '/^pub fn/,$p' "$OUT/consumed_around/crates/consumed_around/src/lib.rt"
"$EVOLVE" -L "$here/library" rebuild "$OUT/consumed_around" "$OUT/consumed_again"
