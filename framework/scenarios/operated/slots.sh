#!/usr/bin/env bash
set -uo pipefail

place="$OUT/slots"
rm -rf "$place"
mkdir -p "$place/tools" "$place/home"
export EVOLVE_HOME="$place/home"
for name in old new; do
  mkdir -p "$place/$name"
  printf '#!/bin/sh\necho %s\n' "$name" > "$place/$name/program.run"
  chmod +x "$place/$name/program.run"
  printf '%s_package.entry\n' "$name" > "$place/$name/entries"
  (cd "$place/$name" && sha256sum program.run entries > record)
done
printf '#!/bin/sh\n[ -z "${CUT_AT:-}" ] || case "$*" in $CUT_AT) kill -9 "$PPID"; exit 1;; esac\nexec %s "$@"\n' "$(command -v mv)" > "$place/tools/mv"
chmod +x "$place/tools/mv"
runs() { "$EVOLVE" live slot 2>&1 | sed 's/^/  /'; }
past() {
  local sha
  while read -r sha; do "$EVOLVE_HOME/slots/slot/$sha.run"; done < "$EVOLVE_HOME/slots/slot/history" | paste -sd' ' | sed 's/^/  history: /'
}
cut_off() { { (CUT_AT="$1" PATH="$place/tools:$PATH" "$EVOLVE" "${@:2}") > /dev/null 2>&1; } 2> /dev/null; }

"$EVOLVE" activate "$place/old" program slot > /dev/null
printf 'an activation cut off before the switch\n'
cut_off '*/live' activate "$place/new" program slot
runs
printf 'the live program is revoked, and not the one that was to come\n'
printf 'old_package\n' > "$EVOLVE_HOME/revoked"
runs
rm "$EVOLVE_HOME/revoked"
printf 'the next activation\n'
"$EVOLVE" activate "$place/new" program slot > /dev/null
runs
past
printf 'a rollback cut off after the switch\n'
cut_off '*/history' rollback slot
runs
"$EVOLVE" activate "$place/new" program slot > /dev/null
past
printf 'twenty activations side by side\n'
for turn in 1 2 3 4 5 6 7 8 9 10; do
  "$EVOLVE" activate "$place/old" program slot > /dev/null &
  "$EVOLVE" activate "$place/new" program slot > /dev/null &
done
wait
wc -l < "$EVOLVE_HOME/slots/slot/history"
[ "$(tail -n 1 "$EVOLVE_HOME/slots/slot/history").run" = "$(readlink "$EVOLVE_HOME/slots/slot/live")" ] && printf 'the last one is live\n'
printf 'twelve permissions given back side by side\n'
for name in a b c d e f g h i j k l; do printf 'pack_%s\n' "$name"; done > "$EVOLVE_HOME/revoked"
for name in a b c d e f g h i j k l; do "$EVOLVE" restore "pack_$name" > /dev/null & done
wait
wc -l < "$EVOLVE_HOME/revoked"
rm -rf "$place"
