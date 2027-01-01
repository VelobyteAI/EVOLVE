#!/usr/bin/env bash

undecided=75
room_needed_mib=16

host_says() {
  local line
  while IFS= read -r line || [ -n "$line" ]; do
    [[ "$line" != "$1 "* ]] || printf '%s\n' "${line#"$1 "}"
  done < "$host/evolve.host"
}

digest() {
  local sum
  read -r sum _ < <(sha256sum) && [ "${#sum}" -eq 64 ] || leave_undecided "a digest could not be taken"
  printf '%s\n' "$sum"
}

leave_undecided() {
  printf 'evolve: %s. That says nothing about any package: ask again\n' "$1" >&2
  exit "$undecided"
}

unwritten() {
  leave_undecided "$1 could not be written, mostly because the disk is full. Make room first"
}

mind_end() {
  case "$1" in 129 | 1[345][0-9]) leave_undecided "$2 did not come to an end of its own (status $1)" ;; esac
}

wrote() {
  "$@" || unwritten "${!#}"
}

put() {
  printf '%s\n' "$2" > "$1" || unwritten "$1"
}

copied() {
  cp -a -H "$1" "$2" || { rm -rf "$2"; unwritten "$2"; }
}

collect() {
  local file="$1" most="$2"
  local -a ended=(0 0)
  shift 2
  "$@" | head -c "$most" > "$file" || ended=("${PIPESTATUS[@]}")
  [ "${ended[1]}" -eq 0 ] || unwritten "$file"
  [ "${ended[0]}" -ne "$undecided" ] || exit "$undecided"
  return "${ended[0]}"
}

has_room() {
  local left
  left="$(df --output=avail -B1048576 "$home" 2> /dev/null | tail -n 1)" || return 0
  [ -z "$left" ] || [ "$left" -ge "$room_needed_mib" ]
}

mind_room() {
  trap 'ended=$?; if [ "$ended" -eq 1 ] && ! has_room; then unwritten "something in $home"; fi' EXIT
}
