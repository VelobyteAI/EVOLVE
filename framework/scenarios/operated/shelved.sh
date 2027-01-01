export EVOLVE_ENGINES="$OUT/engines"
rm -rf "$OUT/engines" "$OUT/first" "$OUT/second"
EVOLVE_HOME="$OUT/first" "$EVOLVE" build 2>&1 > /dev/null
ls "$OUT/engines" | wc -l
EVOLVE_HOME="$OUT/second" "$EVOLVE" build 2>&1 > /dev/null
made() { stat -c %Y "$(EVOLVE_HOME="$OUT/$1" "$EVOLVE" artifacts evolve)/evolve.theorem"; }
first="$(made first)" second="$(made second)"
[ -n "$first" ] && [ "$first" = "$second" ] && printf 'the engine was taken over\n'
kept="$(ls "$OUT"/engines/*)"
cp "$kept" "$OUT/good"
on_full() {
  bwrap --dev-bind / / --size 1610612736 --tmpfs "$OUT/second" bash -c '
    head -c "$((($(df --output=avail -B1048576 "$0" | tail -n 1) - $2) * 1048576))" /dev/zero > "$0/filler"
    EVOLVE_HOME="$0/home" "$1" build > /dev/null 2>&1
    ended=$?
    rm "$0/filler"
    EVOLVE_HOME="$0/home" "$1" build > /dev/null 2>&1
    printf "a good one with too little room ends with %s, and with %s once there is room\n" "$ended" "$?"
  ' "$OUT/second" "$EVOLVE" "$1"
}
for room in 3 60 120 200; do on_full "$room"; done
cmp "$kept" "$OUT/good" && printf 'and it is still kept, and whole\n'
mkdir -p "$OUT/empty" "$OUT/cut"
: > "$OUT/empty/${kept##*/}"
head -c "$(($(stat -c %s "$kept") / 2))" "$kept" > "$OUT/cut/${kept##*/}"
heal() { EVOLVE_ENGINES="$OUT/$1" EVOLVE_HOME="$OUT/$2" "$EVOLVE" build 2>&1 > /dev/null | sed "/(proves /d; s|$OUT/$1/[0-9a-f]*|KEPT|; s|^|$1: |" > "$OUT/$2.said"; }
heal empty third & heal cut fourth & heal cut fifth & wait
cat "$OUT"/{third,fourth,fifth}.said
for place in empty cut; do
  rm -rf "$OUT/second"
  heal "$place" second
  [ -s "$OUT/second.said" ] || [ ! -x "$OUT/second/bin/engine" ] || printf 'the %s one is replaced by one that others take over\n' "$place"
done
rm -rf "$OUT"/{engines,empty,cut,good,first,second,third,fourth,fifth} "$OUT"/*.said
