#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
here="$root/framework/scenarios"
out="$(mktemp -d "${TMPDIR:-/tmp}/evolve-scenarios.XXXXXX")"
tree="$out/tree"
record=""
adopt=""
share=1/1
failed=0
groups=()
for word in "$@"; do
  case "$word" in
    --record) record=1 ;;
    --adopt) adopt=1 ;;
    [1-9]/[1-9]) share="$word" ;;
    *) groups+=("$word") ;;
  esac
done
if [ "${#groups[@]}" -eq 0 ]; then
  mapfile -t groups < <(find "$here" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | LC_ALL=C sort \
    | sed -n "$((${share%/*} % ${share#*/}))~${share#*/}p")
  adopt=1
fi

cases() {
  local group
  for group in "${groups[@]}"; do
    find "$here/$group" -maxdepth 1 \( -name '*.ask' -o -name '*.session' -o -name '*.sh' \) | LC_ALL=C sort
  done
}

answer() {
  local every="$1" file="$2" case="${2%.*}" function question
  function="$(name_of "$case" | tr / _)"
  local -a options=(-p "$(dirname "$case")/problem") words=()
  [ ! -d "$(dirname "$case")/library" ] || options+=(-L "$(dirname "$case")/library")
  [ ! -f "$case.log" ] || options+=(-l "$case.log")
  if [ "$file" = "$case.sh" ]; then
    [ -z "$every" ] || EVOLVE="$tree/evolve" OUT="$out" bash "$file" || true
    return 0
  fi
  if [ "$file" = "$case.session" ]; then
    "$tree/evolve" session "${options[@]}" < "$file" || true
    return 0
  fi
  while IFS= read -r question; do
    read -r -a words <<< "$question"
    case "${words[0]}" in
      realize) [ -z "$every" ] || "$tree/evolve" realize "${options[@]}" "$function" "$out/$function" || true ;;
      run) [ -z "$every" ] || "$tree/evolve" run "$out/$function" "$function" < "$case.input" || true ;;
      *) "$tree/evolve" ask "${options[@]}" "${words[@]}" || true ;;
    esac
  done < "$file"
}

settle() {
  sed -i '/^(proves /d' "$1"
}

name_of() {
  printf '%s/%s' "$(basename "$(dirname "$1")")" "$(basename "$1")"
}

says_engine() {
  printf 'engine   %s, %s\n' "$(sha256sum < "$1" | cut -c1-8)" "$2"
}

bash "$here/tree.sh" "$tree"
engine="$("$tree/evolve" build | tail -n 1)"
says_engine "$engine" 'with the plain finder, and not the one that evolve.config names'
source "$here/inside.sh"
stay_inside "$out/inside"
while IFS= read -r file; do
  case="${file%.*}"
  answer every "$file" > "$out/reply" 2>&1
  settle "$out/reply"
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
done < <(cases)

if [ -n "$adopt" ]; then
  "$tree/evolve" realize -p "$here/self/problem" -l "$here/self/in_place.log" chosen "$out/chosen" > /dev/null
  says_engine "$(EVOLVE_HOME="$out/home" EVOLVE_FINDER="$out/chosen" "$tree/evolve" build | tail -n 1)" 'with the finder realized from self/in_place.log'
  while IFS= read -r file; do
    answer "" "$file" > "$out/reply" 2>&1
    settle "$out/reply"
    EVOLVE_HOME="$out/home" EVOLVE_FINDER="$out/chosen" answer "" "$file" > "$out/adopted" 2>&1
    settle "$out/adopted"
    if ! cmp -s "$out/reply" "$out/adopted"; then
      printf 'DIFFERS  %s under the engine built from the realized finder\n' "$(name_of "${file%.*}")"
      diff "$out/reply" "$out/adopted" | head -n 40 || true
      failed=1
    fi
  done < <(cases)
  [ "$failed" -ne 0 ] || printf 'same     every question under the engine built from the realized finder\n'
else
  printf 'left out the engine built from the realized finder. To try it too, add --adopt\n'
fi
says_engine "$engine" 'as at the start'
rm -rf "$out"
exit "$failed"
