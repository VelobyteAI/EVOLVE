rm -rf "$OUT/grows"
mkdir -p "$OUT/grows/small/many" "$OUT/grows/large/many"
printf '(problem\n  (inputs (d Bytes))\n  (yield (text.fold d) Bytes))\n' > "$OUT/grows/problem"
fill() {
  {
    printf '(package many\n  (use)\n  (mean Step () (fn Nat Prop))'
    seq "$1" | sed 's/.*/\n  (know step_& () () ((Step &)))/' | grep .
    printf '\n  (know any ((n Nat)) () ((Step n)))\n  (mean half () (fn Nat Nat))'
    seq $(($1 / 10)) | sed 's/.*/\n  (know half_& () () ((same (half &) (add & 1))))\n  (recast again_& step_& () (any))/' | grep .
    printf ')\n'
  } > "$OUT/grows/$2/many/package.evolve"
}
fill 1000 small
fill 4000 large
{ for _ in $(seq 60); do printf '(do (state (many.Step 7)))\n(undo)\n'; done; } > "$OUT/grows/asked"
"$EVOLVE" -L "$OUT/grows/large" session -p "$OUT/grows/problem" < "$OUT/grows/asked" | grep -c '^(done '
spent() {
  local TIMEFORMAT=%U best="" took
  for _ in 1 2 3; do
    took="$( { time "$EVOLVE" -L "$OUT/grows/$1" session -p "$OUT/grows/problem" < "$2" > "$OUT/grows/said" 2>&1; } 2>&1 | tr -d .)"
    took=$((10#$took))
    [ -n "$best" ] && [ "$best" -le "$took" ] || best="$took"
  done
  printf '%s\n' "$best"
}
small=$(($(spent small "$OUT/grows/asked") - $(spent small /dev/null)))
large=$(($(spent large "$OUT/grows/asked") - $(spent large /dev/null)))
if [ "$large" -lt $((8 * small + 500)) ]; then
  printf 'four times the library costs no more than a few times as much\n'
else
  printf 'the cost of a step grows faster than the library: %s ms against %s ms\n' "$large" "$small"
fi
term='(text.fold d)'
for _ in $(seq 5); do term="(text.join $term $term)"; done
printf '(problem\n  (inputs (d Bytes))\n  (yield %s Bytes))\n' "$term" > "$OUT/grows/problem"
yes '(ask offers)' | head -n 40 > "$OUT/grows/asked"
printf '(ask offers)\n' > "$OUT/grows/once"
small=$(($(spent small "$OUT/grows/asked") - $(spent small "$OUT/grows/once")))
large=$(($(spent large "$OUT/grows/asked") - $(spent large "$OUT/grows/once")))
if [ "$large" -lt $((2 * small + 300)) ]; then
  printf 'a question costs hardly more on four times the library\n'
else
  printf 'a question gets slower with the library: %s ms against %s ms\n' "$large" "$small"
fi
fits_any='
  (know lifted ((p (fn Nat Prop)) (f (fn Nat Nat)) (g (fn Nat Nat)) (n Nat)) ((Fixed p f) (Follows f g) (p n)) ((p (g n))))'
for size in small large; do
  {
    printf '(package many\n  (use)\n  (mean Step () (fn Nat Prop))\n  (mean Rare () (fn Nat Prop))\n  (mean half () (fn Nat Nat))'
    printf '\n  (mean Fixed () (fn (fn Nat Prop) (fn (fn Nat Nat) Prop)))\n  (mean Follows () (fn (fn Nat Nat) (fn (fn Nat Nat) Prop)))'
    [ "$size" = small ] || printf '%s' "$fits_any"
    seq 4000 | sed 's/.*/\n  (know step_& () () ((Step &)))/' | grep .
    printf ')\n'
  } > "$OUT/grows/$size/many/package.evolve"
done
seq 200 | sed 's/.*/(do (state (many.Rare (many.half (many.half &)))))/' > "$OUT/grows/asked"
without=$(($(spent small "$OUT/grows/asked") - $(spent small /dev/null)))
with=$(($(spent large "$OUT/grows/asked") - $(spent large /dev/null)))
"$EVOLVE" -L "$OUT/grows/large" session -p "$OUT/grows/problem" < "$OUT/grows/asked" | grep -c '(unproved '
if [ "$with" -lt $((2 * without + 200)) ]; then
  printf 'a law that fits any claim makes the others no dearer\n'
else
  printf 'one law that fits any claim makes every claim dearer: %s ms against %s ms\n' "$with" "$without"
fi
rm -rf "$OUT/grows"
