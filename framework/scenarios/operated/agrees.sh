here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
logs=0 stood=0
for log in "$here"/*/*.log; do
  place="$(dirname "$log")"
  [ -f "$place/problem" ] || continue
  options=(-p "$place/problem")
  [ ! -d "$place/library" ] || options+=(-L "$place/library")
  stands="$("$EVOLVE" ask "${options[@]}" "standing $(tr '\n' ' ' < "$log")" 2>&1 || true)"
  realized="$("$EVOLVE" ask "${options[@]}" -l "$log" 'realize asked' 2>&1 || true)"
  [[ "$stands" == "(standing"* ]] || continue
  logs=$((logs + 1))
  if [[ "$stands" == *"(log "* ]]; then stands=yes; else stands=no; fi
  if [[ "$realized" == "(realize"* ]]; then realized=yes; else realized=no; fi
  [ "$stands" = "$realized" ] || printf 'standing says %s and realize says %s of %s/%s\n' "$stands" "$realized" "$(basename "$place")" "$(basename "$log")"
  [ "$stands" = no ] || stood=$((stood + 1))
done
[ "$logs" -gt 40 ] && [ "$stood" -gt 30 ] && printf 'standing agrees with realize\n'
"$EVOLVE" ask -p "$here/obligation/problem" -l "$here/obligation/fused.log" check
