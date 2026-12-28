#!/usr/bin/env bash

shared_place="${EVOLVE_SHARED:-https://evocompiler.com/network}"

shared_curl() {
  curl -fsS --compressed --proto =https --max-time 120 --max-filesize 67108864 -A evolve "$@"
}

shared_asks() {
  [ -n "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ] && [ -n "${ACTIONS_ID_TOKEN_REQUEST_TOKEN:-}" ]
}

shared_call() {
  local bearer="$1" path="$2" reply status
  shift 2
  reply="$(curl -sS --compressed --proto =https --max-time 120 --max-filesize 67108864 -A evolve -K - "$@" \
    -w '\n%{http_code}' "$shared_place/$path" <<< "header = \"Authorization: Bearer $bearer\"")" || fail "no answer from $shared_place/$path"
  status="${reply##*$'\n'}"
  case "$status" in
    200) printf '%s\n' "${reply%$'\n'*}" ;;
    401) return 41 ;;
    403) fail "$shared_place answers projects that share. Commit what evolve init wrote to the default branch, with SHARE, and wait until Graphide passed it once" ;;
    503) fail "$shared_place/$path cannot answer now, so try again later" ;;
    *) fail "$shared_place/$path answers with status $status" ;;
  esac
}

shared_register() {
  local ticket reply
  [[ "$1" =~ ^[0-9a-f]{64}$ ]] || fail "not the hash of a key: $1"
  shared_asks || fail "only a job in GitHub Actions with the permission id-token: write can connect a key"
  ticket="$(curl -fsS --proto =https --max-time 60 -K - "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=$shared_place/keys" \
    <<< "header = \"Authorization: Bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN\"" | jq -er .value)" || fail "GitHub gave no token that says which repository asks"
  reply="$(shared_call "$ticket" keys -H 'Content-Type: application/json' --data-raw "{\"schema\":\"evolve.key.1\",\"key\":\"$1\"}")" \
    || { [ "$?" -ne 41 ] || fail "$shared_place does not accept the token that GitHub gave"; exit 1; }
  jq -er 'select(.schema == "evolve.key.1") | .expires | select(test("\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z\\z"))' <<< "$reply" 2> /dev/null \
    || fail "$shared_place/keys does not say how long the key is good for"
}

shared_through() {
  local project="$1" key="$2" ticket="" run="" status="" said until
  command -v gh > /dev/null || fail "connecting this machine needs gh, the command of GitHub, signed in"
  gh api "repos/$project" --jq .visibility > /dev/null 2>&1 || fail "gh cannot see $project, so sign in with: gh auth login"
  [ "$(gh api "repos/$project/actions/workflows/evolve-key.yml" --jq .state 2> /dev/null)" = active ] \
    || fail "$project has no active workflow evolve-key on its default branch. Run evolve init and commit what it writes"
  ticket="$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
  gh workflow run evolve-key.yml -R "$project" -f "key=$key" -f "ticket=$ticket" > /dev/null || fail "evolve-key could not be started in $project"
  for _ in $(seq 90); do
    sleep "${EVOLVE_KEY_PACE:-4}"
    read -r run status < <(gh run list -R "$project" --workflow evolve-key.yml --limit 20 --json databaseId,displayTitle,status \
      --jq ".[] | select(.displayTitle == \"evolve-key $ticket\") | \"\(.databaseId) \(.status)\"") || continue
    [ "$status" != completed ] || break
  done
  [ -n "$run" ] || fail "the run of evolve-key in $project did not appear"
  [ "$status" = completed ] || fail "run $run of evolve-key in $project has not ended yet"
  said="$(gh run view "$run" -R "$project" --log)" || fail "the log of run $run in $project cannot be read"
  until="$(sed -nE 's/^.*[0-9]Z \(connected until ([0-9TZ:.-]+)\)$/\1/p' <<< "$said" | tail -n 1)"
  if [ -z "$until" ]; then
    said="$(sed -nE 's/^.*[0-9]Z evolve: ([[:print:]]*)$/\1/p' <<< "$said" | tail -n 1)"
    fail "${said:-run $run of evolve-key in $project failed}"
  fi
  printf '%s\n' "$until"
}

shared_key_file() {
  local place="${shared_place#*://}"
  printf '%s\n' "${XDG_CONFIG_HOME:-$HOME/.config}/evolve/keys/${place//\//_}/${1/\//_}"
}

shared_key_kept() {
  local file secret="" until=""
  file="$(shared_key_file "$1")"
  [ ! -f "$file" ] || read -r secret until < "$file" || true
  [ -n "$until" ] && [ "$(date -d "$until" +%s 2> /dev/null || echo 0)" -gt "$(($(date +%s) + 60))" ] || return 1
  printf '%s\n' "$secret"
}

shared_statements() {
  local form="$2" secret place="${shared_place#*://}" kept status
  secret="$(shared_key_kept "$1")" || { printf 'this machine is not connected, which evolve fetch library does\n'; return 1; }
  kept="${XDG_CACHE_HOME:-$HOME/.cache}/evolve/statements/${place//\//_}"
  mkdir -p "$kept"
  [ -f "$kept/list" ] && [ -f "$kept/etag" ] || : > "$kept/etag"
  status="$(curl -sS --compressed --proto =https --max-time 20 --max-filesize 67108864 -A evolve -K - --etag-compare "$kept/etag" \
    --etag-save "$kept/etag.$$" -o "$kept/list.$$" -w '%{http_code}' "$shared_place/statements" \
    <<< "header = \"Authorization: Bearer $secret\"" 2> /dev/null)" || status=none
  if [ "$status" = 200 ]; then
    mv -f "$kept/list.$$" "$kept/list"
    if [ -f "$kept/etag.$$" ]; then mv -f "$kept/etag.$$" "$kept/etag"; else : > "$kept/etag"; fi
  fi
  rm -f "$kept/list.$$" "$kept/etag.$$"
  case "$status" in
    200 | 304) ;;
    401) printf 'the key of this machine is not accepted, and evolve fetch library renews it\n'; return 1 ;;
    403) printf '%s answers projects that share\n' "$shared_place"; return 1 ;;
    *) printf 'no answer from %s/statements\n' "$shared_place"; return 1 ;;
  esac
  [ "$(head -n 1 "$kept/list" 2> /dev/null)" = "$form" ] || { printf '%s has the statements in another form than this version\n' "$shared_place"; return 1; }
  printf '%s\n' "$kept/list"
}

shared_key() {
  local project="$1" renew="$2" file secret="" until="" hash
  if [ -z "$renew" ] && shared_key_kept "$project"; then return 0; fi
  file="$(shared_key_file "$project")"
  secret="evolve_$(od -An -v -N32 -tx1 /dev/urandom | tr -d ' \n')"
  hash="$(printf '%s' "$secret" | sha256sum | cut -d' ' -f1)"
  printf '(connects this machine to %s as %s, with a key that it renews when it expires)\n' "$shared_place" "$project" >&2
  if shared_asks; then
    until="$(shared_register "$hash")" || exit 1
  else
    until="$(shared_through "$project" "$hash")" || exit 1
  fi
  (umask 077; mkdir -p "${file%/*}"; printf '%s %s\n' "$secret" "$until" > "$file.next"; mv -f "$file.next" "$file")
  printf '%s\n' "$secret"
}

shared_open() {
  local reply renew
  for renew in "" yes; do
    shared_secret="$(shared_key "$1" "$renew")" || exit 1
    reply="$(shared_call "$shared_secret" packages)" && break
    [ "$?" -eq 41 ] || exit 1
    [ -z "$renew" ] || fail "$shared_place does not accept the key that it connected"
  done
  shared_listed="$(jq -r --arg prover "$prover" '.packages[] | select((.prover // "rattle") == $prover) | select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z")))
    | [.name, .source, (.uses // [] | map(select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z"))) | "\(.name)@\(.source)") | join(" "))] | join(" ")' \
    <<< "$reply" 2> /dev/null)" || fail "$shared_place does not list packages"
}

shared_answers() {
  local reply
  reply="$(shared_call "$shared_secret" find -H 'Content-Type: application/json' --data-raw "$1")" \
    || { [ "$?" -ne 41 ] || fail "$shared_place/find does not accept the key"; exit 1; }
  jq -r 'select(.schema == "evolve.find.1") | (if .complete == false then "+" else empty end), (.packages[]
    | select((.name | test("\\A[a-z][a-z0-9_]*\\z")) and (.source | test("\\A[0-9a-f]{64}\\z"))) | "\(.name)@\(.source)")' \
    <<< "$reply" 2> /dev/null || fail "$shared_place/find does not answer with packages"
}

shared_packages() {
  local into="$1" wanted
  shift
  {
    printf 'header = "Authorization: Bearer %s"\n' "$shared_secret"
    for wanted in "$@"; do
      printf 'url = "%s"\noutput = "%s"\n' "$shared_place/packages/${wanted#*@}" "$into/${wanted%%@*}.reply"
    done
  } | shared_curl --retry 5 --parallel --parallel-max 4 --fail-early -K - || fail "not every package arrived from $shared_place"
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
