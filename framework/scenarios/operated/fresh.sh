here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)/partners"
added='(do (state (partners.Partner text.fold text.squeeze)))'
printf '%s\n' '(ask offers (yield))' "$added" '(ask offers (yield))' '(ask audit)' \
  '(undo)' '(ask offers (yield))' '(ask audit)' "$added" '(ask offers (yield))' '(ask audit)' \
  | "$EVOLVE" -L "$here/library" session -p "$here/problem" \
  | sed -n -e '/(rewrite partners.stands 0 forth)/,/(status/s/^ *(status \([a-z]*\).*/\1/p' -e 's/^(audit \([a-z]*\) .*/kept and fresh: \1/p'
