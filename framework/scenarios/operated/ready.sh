bash "$(dirname -- "$0")/../rest.sh" "$OUT/rest"
offered() {
  printf '%s\n' '(ask offers (yield))' | "$EVOLVE" -L "$OUT/rest" session -p "$OUT/ready" \
    | sed -n "/^  (offer (yield) (rewrite $1 /,/(status/p" | grep -oE '\(status [a-z]*\)' | head -n 1 | sed "s/^/$1 /"
}
problem() { printf '(problem\n  (inputs %s)\n  (yield %s Bytes))\n' "$1" "$2" > "$OUT/ready"; }
problem '(x Bytes)' '(text.fold (text.twice x))'
offered text_fold_twice.fold_twice
problem '(x Bytes)' '(text.squeeze (text.twice x))'
offered text_squeeze_twice.squeeze_twice
problem '(x Bytes) (y Bytes)' '(rows.joined (rows.each text.fold (rows.rows (text.join (text.stamp x) y))))'
offered line_chunks.together
rm -rf "$OUT/ready" "$OUT/rest"
