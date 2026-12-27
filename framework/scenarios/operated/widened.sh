here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
problem="$here/obligation/problem"
general="$here/widened/library"
"$EVOLVE" -L "$general" admit closed_join 2>&1 | tail -n 1
found() { grep -oE '\((log|fit) .*' | sed 's/)*$//' | LC_ALL=C sort -u; }
for question in 'parts 2' 'candidates 2'; do
  "$EVOLVE" ask -p "$problem" "$question" | found > "$OUT/without"
  "$EVOLVE" -L "$general" ask -p "$problem" "$question" | found > "$OUT/with"
  [ -s "$OUT/without" ] && [ -z "$(LC_ALL=C comm -23 "$OUT/without" "$OUT/with")" ] && printf '%s keeps what it found\n' "$question"
done
bash "$here/rest.sh" "$OUT/rest"
seen=""
tried=0
while IFS= read -r package; do
  for question in 'parts 2' 'candidates 2'; do
    printf '(revoke %s)\n(ask %s)\n' "$package" "$question" | "$EVOLVE" -L "$OUT/rest" session -p "$problem" | found > "$OUT/without"
    printf '(ask %s)\n' "$question" | "$EVOLVE" -L "$OUT/rest" session -p "$problem" | found > "$OUT/with"
    if ! cmp -s "$OUT/without" "$OUT/with"; then seen=1; fi
    LC_ALL=C comm -23 "$OUT/without" "$OUT/with" | sed "s/^/$package takes away from $question: /"
  done
  printf '(revoke %s)\n' "$package" | "$EVOLVE" -L "$OUT/rest" session -p "$problem" 2>&1 | grep -q error && printf '%s is not in the library that is tried\n' "$package"
  tried=$((tried + 1))
done < <(cd "$here/../../library" && grep -l '^  (recast' */package.evolve | cut -d/ -f1)
[ "$tried" -gt 2 ] && [ -n "$seen" ] && printf 'no package of the library takes a choice away\n'
rm -rf "$OUT/with" "$OUT/without" "$OUT/rest"
