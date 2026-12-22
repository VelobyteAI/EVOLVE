#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
here="$root/framework/scenarios"
out="$(mktemp -d "${TMPDIR:-/tmp}/evolve-scenarios.XXXXXX")"
record=""
failed=0
[ "${1:-}" != --record ] || record=1

answer() {
  local every="$1" case="$2" function="$3" question
  local -a options=(-p "$(dirname "$case")/problem") words=()
  [ ! -f "$case.log" ] || options+=(-l "$case.log")
  while IFS= read -r question; do
    read -r -a words <<< "$question"
    case "${words[0]}" in
      realize) [ -z "$every" ] || "$root/evolve" realize "${options[@]}" "$function" "$out/$function" || true ;;
      run) [ -z "$every" ] || "$root/evolve" run "$out/$function" "$function" < "$case.input" || true ;;
      *) "$root/evolve" ask "${options[@]}" "${words[@]}" || true ;;
    esac
  done < "$case.ask"
}

name_of() {
  printf '%s/%s' "$(basename "$(dirname "$1")")" "$(basename "$1")"
}

"$root/evolve" build > /dev/null
for ask in "$here"/*/*.ask; do
  case="${ask%.ask}"
  function="$(name_of "$case" | tr / _)"
  answer every "$case" "$function" > "$out/reply" 2>&1
  if [ -n "$record" ]; then
    cp "$out/reply" "$case.reply"
    printf 'recorded %s\n' "$(name_of "$case")"
  elif cmp -s "$case.reply" "$out/reply"; then
    printf 'same     %s\n' "$(name_of "$case")"
  else
    printf 'DIFFERS  %s\n' "$(name_of "$case")"
    diff "$case.reply" "$out/reply" | head -n 40 || true
    failed=1
  fi
done

"$root/evolve" realize -p "$here/self/problem" -l "$here/self/in_place.log" chosen "$out/chosen" > /dev/null
for ask in "$here"/*/*.ask; do
  case="${ask%.ask}"
  answer "" "$case" "" > "$out/reply" 2>&1
  EVOLVE_HOME="$out/home" EVOLVE_FINDER="$out/chosen" answer "" "$case" "" > "$out/adopted" 2>&1
  if ! cmp -s "$out/reply" "$out/adopted"; then
    printf 'DIFFERS  %s under the engine built from the realized finder\n' "$(name_of "$case")"
    diff "$out/reply" "$out/adopted" | head -n 40 || true
    failed=1
  fi
done
[ "$failed" -ne 0 ] || printf 'same     every question under the engine built from the realized finder\n'
rm -rf "$out"
exit "$failed"
