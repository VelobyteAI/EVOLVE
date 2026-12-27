here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
sessions=0 audits=0
asked_after_each() {
  local line opens closes depth=0
  printf '(ask offers)\n(ask audit)\n'
  while IFS= read -r line || [ -n "$line" ]; do
    printf '%s\n' "$line"
    opens="${line//[^(]/}" closes="${line//[^)]/}"
    depth=$((depth + ${#opens} - ${#closes}))
    [ "$depth" -ne 0 ] || printf '(ask offers)\n(ask audit)\n'
  done < "$1"
}
for session in "$here"/*/*.session; do
  place="$(dirname "$session")"
  options=(-p "$place/problem")
  [ ! -d "$place/library" ] || options+=(-L "$place/library")
  [ ! -f "${session%.session}.log" ] || options+=(-l "${session%.session}.log")
  asked_after_each "$session" | "$EVOLVE" session "${options[@]}" > "$OUT/audited" 2>&1 || true
  sessions=$((sessions + 1))
  audits=$((audits + $(grep -c '^(audit same' "$OUT/audited" || true)))
  ! grep -q '^(audit differs' "$OUT/audited" || printf 'a kept answer differs from a fresh one in %s/%s\n' "$(basename "$place")" "$(basename "$session")"
done
[ "$sessions" -gt 50 ] && [ "$audits" -gt 500 ] && printf 'asked again after each step of every session\n'
rm -f "$OUT/audited"
