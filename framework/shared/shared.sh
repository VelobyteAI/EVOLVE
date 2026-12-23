#!/usr/bin/env bash

shared_place="${EVOLVE_SHARED:-https://evocompiler.com/network}"

shared_get() {
  curl -fsS --proto =https --max-time 120 --max-filesize 67108864 -A evolve "$shared_place/$1" \
    || fail "no answer from $shared_place/$1"
}

shared_list() {
  local reply
  reply="$(shared_get packages)" || exit 1
  jq -r '.packages[] | select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z")))
    | [.name, .source, (.uses // [] | map(select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z"))) | "\(.name)@\(.source)") | join(" "))] | join(" ")' \
    <<< "$reply" 2> /dev/null || fail "$shared_place does not list packages"
}

shared_package() {
  local name="$1" source="$2" dir="$3" reply path
  reply="$dir.reply"
  shared_get "packages/$source" > "$reply" || exit 1
  jq -e --arg form "\\A$package_file\\z" '.files | type == "object" and length > 0
    and all(to_entries[]; (.key | test($form)) and (.value | type == "string" and utf8bytelength <= 262144))' \
    "$reply" > /dev/null 2>&1 || fail "$name@$source has files that a package cannot have"
  while IFS= read -r path; do
    mkdir -p "$(dirname "$dir/$path")"
    jq -j --arg path "$path" '.files[$path]' "$reply" > "$dir/$path"
  done < <(jq -r '.files | keys[]' "$reply")
  rm "$reply"
}
