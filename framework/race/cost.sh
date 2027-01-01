#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/evolve-cost.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT

draw_work() {
  local draw="$1" into="$2" group file case number=0 size
  RANDOM="$draw"
  rm -rf "$into"
  mkdir -p "$into"
  for group in "$root"/framework/scenarios/*/; do
    local -a cases=()
    for file in "$group"*.ask "$group"*.session; do
      [ ! -f "$file" ] || cases+=("$file")
    done
    [ "${#cases[@]}" -gt 0 ] || continue
    file="${cases[RANDOM % ${#cases[@]}]}"
    case="${file%.*}"
    number=$((number + 1))
    {
      problem_file=""
      log_file=""
      [ ! -f "${group}problem" ] || problem_file="${group}problem"
      [ ! -f "$case.log" ] || log_file="$case.log"
      printf '(limits (depth 6) (budget 64) (forms 64))\n'
      cat "$root/framework/engine/package.evolve"
      while IFS= read -r size; do cat "$root/library/$size/package.evolve"; done < "$root/framework/scenarios/packages"
      [ ! -d "${group}library" ] || cat "${group}library"/*/package.evolve
      cat ${problem_file:+"$problem_file"} ${log_file:+"$log_file"} /dev/null
      if [ "$file" = "$case.ask" ]; then grep -vE '^(realize|run)' "$file" | sed 's/.*/(ask &)/' || true; else cat "$file"; fi
    } > "$into/$number"
  done
  for size in 200 400 800; do
    number=$((number + 1))
    bash "$root/framework/race/library" "$((size + RANDOM % size))" "$((40 + RANDOM % 20))" 8 > "$into/$number"
  done
}

charge() {
  local engine="$1" work="$2" out="$3" file user system wall
  local TIMEFORMAT='%U %S %R'
  rm -rf "$out"
  mkdir -p "$out"
  {
    time for file in "$work"/*; do
      (ulimit -v 8388608; exec timeout 60 "$engine") < "$file" > "$out/${file##*/}" 2>&1 || printf 'stopped\n' >> "$out/${file##*/}"
    done
  } 2> "$scratch/time"
  read -r user system wall < "$scratch/time"
  user=$((10#${user/./} + 10#${system/./}))
  wall=$((2 * 10#${wall/./}))
  printf '%s\n' "$((user > wall ? user : wall))"
}

draw_work "$2" "$scratch/work"
charge "$1/bin/engine" "$scratch/work" "$scratch/answers"
(cd "$scratch/answers" && sha256sum *)
