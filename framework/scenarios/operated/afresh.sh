here="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
rm -rf "$OUT/afresh" "$OUT/afresh_home"
mkdir -p "$OUT/afresh"
bash "$here/rest.sh" "$OUT/afresh/library" > /dev/null
export EVOLVE_LIBRARY="$OUT/afresh/library"
"$EVOLVE" admit map_steps row_maps > "$OUT/afresh/said" 2>&1 || tail -n 5 "$OUT/afresh/said"
"$EVOLVE" keep "$OUT/afresh/proofs" > /dev/null 2>&1
for name in map_steps row_maps; do printf '\n' >> "$OUT/afresh/library/$name/specs/Lib.antt"; done
for threads in 1 16; do
  printf 'a fresh home, two packages changed, %s threads\n' "$threads"
  rm -rf "$OUT/afresh_home"
  export EVOLVE_HOME="$OUT/afresh_home" EVOLVE_THREADS="$threads"
  "$EVOLVE" kept "$OUT/afresh/proofs" > /dev/null
  "$EVOLVE" admit map_steps row_maps > "$OUT/afresh/said" 2>&1 || tail -n 5 "$OUT/afresh/said"
  grep -E '^\((proves|verified) ' "$OUT/afresh/said" | LC_ALL=C sort | sed 's/^/  /'
done
rm -rf "$OUT/afresh" "$OUT/afresh_home"
