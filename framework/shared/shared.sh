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

shared_asks() {
  [ -n "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ] && [ -n "${ACTIONS_ID_TOKEN_REQUEST_TOKEN:-}" ]
}

shared_answers() {
  local asked="$1" ticket reply status
  ticket="$(curl -fsS --proto =https --max-time 60 -K - "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=$shared_place/find" \
    <<< "header = \"Authorization: Bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN\"" | jq -er .value)" || fail "GitHub gave no token that says which repository asks"
  reply="$(curl -sS --proto =https --max-time 120 --max-filesize 1048576 -A evolve -K - -H 'Content-Type: application/json' \
    --data-raw "$asked" -w '\n%{http_code}' "$shared_place/find" <<< "header = \"Authorization: Bearer $ticket\"")" || fail "no answer from $shared_place/find"
  status="${reply##*$'\n'}"
  case "$status" in
    200) ;;
    403) fail "$shared_place answers only projects that share a package of their own" ;;
    *) fail "$shared_place/find answers with status $status" ;;
  esac
  jq -r 'select(.schema == "evolve.find.1") | .packages[]
    | select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z"))) | "\(.name)@\(.source)"' \
    <<< "${reply%$'\n'*}" 2> /dev/null || fail "$shared_place/find does not answer with packages"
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
