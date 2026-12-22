here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
"$EVOLVE" -L "$here/library" realize -p "$here/problem" -l "$here/joined.log" held_lives "$OUT/held_lives"
grep -c 'impl machine::Machine<l>' "$OUT/held_lives/crates/held_lives/src/lib.rt"
"$EVOLVE" -L "$here/library" rebuild "$OUT/held_lives" "$OUT/held_again"
