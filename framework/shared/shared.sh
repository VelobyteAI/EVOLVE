#!/usr/bin/env bash

shared_place="${EVOLVE_SHARED:-https://evocompiler.com/network}"

shared_curl() {
  curl -fsS --compressed --proto =https --max-time 120 --max-filesize 67108864 -A evolve "$@"
}

shared_get() {
  shared_curl "$shared_place/$1" || fail "no answer from $shared_place/$1"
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
    401) fail "$shared_place does not accept the token that GitHub gave" ;;
    403) fail "$shared_place does not answer this project yet. It answers projects that share a package of their own" ;;
    503) fail "$shared_place/find cannot answer now, so try again later" ;;
    *) fail "$shared_place/find answers with status $status" ;;
  esac
  jq -r 'select(.schema == "evolve.find.1") | .packages[]
    | select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z"))) | "\(.name)@\(.source)"' \
    <<< "${reply%$'\n'*}" 2> /dev/null || fail "$shared_place/find does not answer with packages"
}

shared_through() {
  local project="$1" ticket="" run="" status="" said
  shift
  ticket="$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
  gh workflow run evolve-find.yml -R "$project" -f "identities=$*" -f "ticket=$ticket" > /dev/null || fail "evolve-find could not be started in $project"
  for _ in $(seq 90); do
    sleep "${EVOLVE_FIND_PACE:-4}"
    read -r run status < <(gh run list -R "$project" --workflow evolve-find.yml --limit 20 --json databaseId,displayTitle,status \
      --jq ".[] | select(.displayTitle == \"evolve-find $ticket\") | \"\(.databaseId) \(.status)\"") || continue
    [ "$status" != completed ] || break
  done
  [ -n "$run" ] || fail "the run of evolve-find in $project did not appear"
  [ "$status" = completed ] || fail "run $run of evolve-find in $project has not ended yet"
  said="$(gh run view "$run" -R "$project" --log)" || fail "the log of run $run in $project cannot be read"
  if [ "$(gh run view "$run" -R "$project" --json conclusion --jq .conclusion)" != success ]; then
    said="$(sed -nE 's/^.*[0-9]Z evolve: ([[:print:]]*)$/\1/p' <<< "$said" | tail -n 1)"
    fail "${said:-run $run of evolve-find in $project failed}"
  fi
  sed -nE 's/^.*[0-9]Z \(found ([a-z][a-z0-9_]*@[0-9a-f]{64})\)$/\1/p' <<< "$said"
}

shared_packages() {
  local into="$1" wanted
  shift
  for wanted in "$@"; do
    printf 'url = "%s"\noutput = "%s"\n' "$shared_place/packages/${wanted#*@}" "$into/${wanted%%@*}.reply"
  done | shared_curl --retry 5 --parallel --parallel-max 4 --fail-early -K - || fail "not every package arrived from $shared_place"
  for wanted in "$@"; do unpack_shared "${wanted%%@*}" "${wanted#*@}" "$into/${wanted%%@*}"; done
}

unpack_shared() {
  local name="$1" source="$2" dir="$3" reply at
  local -a lines=()
  reply="$dir.reply"
  jq -e --arg form "\\A$package_file\\z" '.files | type == "object" and length > 0
    and all(to_entries[]; (.key | test($form)) and (.value | type == "string" and utf8bytelength <= 262144))' \
    "$reply" > /dev/null 2>&1 || fail "$name@$source has files that a package cannot have"
  mkdir -p "$dir"
  jq -r '.files | keys[] | select(contains("/")) | sub("/[^/]*$"; "")' "$reply" | LC_ALL=C sort -u | (cd "$dir" && xargs -r mkdir -p)
  mapfile -t lines < <(jq -r '.files | to_entries[] | .key, (.value | split("\\") | join("\\\\") | split("\n") | join("\\n"))' "$reply")
  for ((at = 0; at + 1 < ${#lines[@]}; at += 2)); do
    printf '%b' "${lines[at + 1]}" > "$dir/${lines[at]}"
  done
  rm "$reply"
}
