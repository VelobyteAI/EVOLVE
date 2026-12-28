rm -rf "$OUT/afresh" "$OUT/afresh_home"
mkdir -p "$OUT/afresh"
"$EVOLVE" admit map_steps row_maps > /dev/null 2>&1
"$EVOLVE" keep "$OUT/afresh/proofs" > /dev/null 2>&1
for name in map_steps row_maps; do
  cp -R "$(dirname "$EVOLVE")/library/$name" "$OUT/afresh/$name"
  [ -f "$OUT/afresh/$name/specs/Lib.antt" ] || { mkdir -p "$OUT/afresh/$name/specs"; : > "$OUT/afresh/$name/specs/Lib.antt"; }
  printf '\n' >> "$OUT/afresh/$name/specs/Lib.antt"
  mkdir -p "$OUT/afresh/library"
  mv "$OUT/afresh/$name" "$OUT/afresh/library/$name"
done
export EVOLVE_LIBRARY="$OUT/afresh/library"
for threads in 1 16; do
  printf 'a fresh home, two packages changed, %s threads\n' "$threads"
  rm -rf "$OUT/afresh_home"
  export EVOLVE_HOME="$OUT/afresh_home" EVOLVE_THREADS="$threads"
  "$EVOLVE" kept "$OUT/afresh/proofs" > /dev/null
  "$EVOLVE" admit map_steps row_maps > "$OUT/afresh/said" 2>&1 || tail -n 5 "$OUT/afresh/said"
  grep -E '^\((proves|verified) ' "$OUT/afresh/said" | LC_ALL=C sort | sed 's/^/  /'
done
rm -rf "$OUT/afresh" "$OUT/afresh_home"
