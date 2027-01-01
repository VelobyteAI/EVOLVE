#!/usr/bin/env bash
set -uo pipefail

evolve="$1" own="$2" small="$3" levels=16
shift 3
if [ -z "${EVOLVE_SMALL:-}" ]; then
  mib="$(du -smc "$own"/{lean_base,lean_programs}/*/ "${@/#/$own/work/bazel-out/k8-fastbuild/bin/}" | tail -n 1 | cut -f1)"
  mkdir -p "$small"
  exec bwrap --dev-bind / / --size "$(((mib * 2 + 8) * 1048576))" --tmpfs "$small" --setenv EVOLVE_SMALL "$mib" bash "$0" "$evolve" "$own" "$small" "$@"
fi
ended=() broken=0
set -m
for ((turn = 0; turn < 3 * levels; turn++)); do
  level="$((turn % levels))"
  rm -rf "${small:?}"/*
  mkdir "$small/home"
  free="$(($(df --output=avail -B1024 "$small" | tail -n 1) - EVOLVE_SMALL * 1024 * level / levels))"
  head -c "$((free * 1024))" /dev/zero > "$small/filler"
  code=0
  EVOLVE_HOME="$small/home" "$evolve" take "$own" "$@" 2> "$small.said" &
  if [ "$turn" -ge "$levels" ]; then
    sleep "0.$(printf '%03d' "$((20 + turn * 5 % 160))")"
    [ "$!" -le 1 ] || kill -KILL -- "-$!" 2> /dev/null || true
  fi
  wait "$!" 2> /dev/null || code="$?"
  [ "$turn" -ge "$levels" ] || ended+=("$code")
  [ "$code" -eq 0 ] || [ "$code" -eq 75 ] || { [ "$code" -eq 137 ] && [ "$turn" -ge "$levels" ]; } || { printf 'at level %s it ended with %s: %s\n' "$level" "$code" "$(tail -n 1 "$small.said")"; broken=1; }
  rm "$small/filler"
  for part in "$small"/home/{lean_base,lean_programs,stamps,work/bazel-out/k8-fastbuild/bin}/*; do
    [ -e "$part" ] && [[ "$part" != *.taken ]] || continue
    diff -r "$own/${part#"$small/home/"}" "$part" > /dev/null || { printf 'at level %s %s is there and not whole\n' "$level" "${part#"$small/home/"}"; broken=1; }
  done
  EVOLVE_HOME="$small/home" "$evolve" take "$own" "$@" || broken=1
  for part in lean_base lean_programs $(printf 'stamps/%s ' "$@") $(printf 'work/bazel-out/k8-fastbuild/bin/%s ' "$@"); do
    diff -r "$own/$part" "$small/home/$part" > /dev/null || { printf 'at level %s %s is not whole after a second take\n' "$level" "$part"; broken=1; }
  done
done
[ "$(printf '%s\n' "${ended[@]}" | grep -c 75)" -ge 14 ] || { printf 'the disk was hardly ever full: %s\n' "${ended[*]}"; broken=1; }
[ "$broken" -ne 0 ] || printf 'a disk that fills up while packages are taken leaves nothing half there, killed or not, and the next take heals it\n'
