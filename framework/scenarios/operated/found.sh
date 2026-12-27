shared="$OUT/shared"
rm -rf "$shared" "$OUT/bin" "$OUT/mine"
mkdir -p "$shared" "$OUT/bin" "$OUT/mine/plans/specs" "$OUT/mine/secret/specs"
cat > "$OUT/bin/curl" << 'EOF'
#!/usr/bin/env bash
read -r line
bearer="${line#header = \"Authorization: Bearer }"
bearer="${bearer%\"}"
sent=""
for ((at = 1; at < $#; at++)); do [ "${!at}" != --data-raw ] || { at=$((at + 1)); sent="${!at}"; }; done
known() { [ "$(printf '%s' "$bearer" | sha256sum | cut -d' ' -f1)" = "$(cat "$SHARED/key" 2> /dev/null)" ]; }
case "${*: -1:1}" in
  "https://token.invalid/?a=b&audience=https://shared.invalid/keys")
    [ "$bearer" = asker ] || exit 22
    printf '{"value": "signed"}\n'
    ;;
  https://shared.invalid/keys)
    [ "$bearer" = signed ] || exit 22
    [ ! -e "$SHARED/closed" ] || { printf '{"error":"not_connected"}\n403'; exit; }
    jq -r 'select(.schema == "evolve.key.1") | .key' <<< "$sent" > "$SHARED/key"
    printf '{"schema":"evolve.key.1","expires":"2999-01-01T00:00:00.000Z"}\n200'
    ;;
  https://shared.invalid/packages) if known; then cat "$SHARED/list"; printf '200'; else printf '{"error":"key_required"}\n401'; fi ;;
  https://shared.invalid/find)
    known || { printf '{"error":"key_required"}\n401'; exit; }
    jq -e '(keys == ["schema", "uses"]) and (.uses | length >= 1 and length <= 64) and all(.uses[]; test("\\A[0-9a-f]{64}\\z"))' <<< "$sent" > /dev/null \
      || { printf '{"error":"bad_request"}\n400'; exit; }
    printf '%s\n' "$sent" > "$SHARED/asked"
    cat "$SHARED/answer"
    ;;
  *) exit 6 ;;
esac
EOF
chmod +x "$OUT/bin/curl"
export PATH="$OUT/bin:$PATH" SHARED="$shared" EVOLVE_SHARED=https://shared.invalid EVOLVE_LIBRARY="$OUT/mine" XDG_CONFIG_HOME="$OUT/config"
unset ACTIONS_ID_TOKEN_REQUEST_URL ACTIONS_ID_TOKEN_REQUEST_TOKEN GITHUB_REPOSITORY
printf '(package plans\n  (use)\n  (mean Limit () (fn Nat Prop))\n  (mean cap () Nat))\n' > "$OUT/mine/plans/package.evolve"
printf 'abbrev pub Limit : ℕ → Type 0\nabbrev pub cap : ℕ\n' > "$OUT/mine/plans/specs/Lib.antt"
source="$(cd "$OUT/mine/plans" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
printf 'about it\n' > "$OUT/mine/plans/README.md"
printf '(package secret\n  (use)\n  (mean Private () (fn Nat Prop)))\n' > "$OUT/mine/secret/package.evolve"
printf 'abbrev pub Private : ℕ → Type 0\n' > "$OUT/mine/secret/specs/Lib.antt"
other="$(printf other | sha256sum | cut -d' ' -f1)"
printf '{"packages": [{"name": "plans", "source": "%s"}]}\n' "$source" > "$shared/list"
printf '(problem\n  (inputs (view Nat))\n  (assume (plans.Limit view) (secret.Private view))\n  (yield view Nat))\n' > "$OUT/asked.problem"
printf '(problem\n  (inputs (view Nat))\n  (assume (secret.Private view))\n  (yield view Nat))\n' > "$OUT/private.problem"
hidden() { sed -E "s/[0-9a-f]{64}/IDENTITY/g; s|$OUT|OUT|g"; }
ask() {
  "$EVOLVE" find -p "$@" 2>&1 | hidden
  printf 'status %s\n' "${PIPESTATUS[0]}"
}
answer() { printf '%s\n%s' "$1" "$2" > "$shared/answer"; }
ask "$OUT/asked.problem"
git init -q "$OUT/host"
git -C "$OUT/host" remote add origin git@github.com:someone/theirs.git
printf 'library parts\n' > "$OUT/host/evolve.host"
cat > "$OUT/bin/gh" << 'EOF'
#!/usr/bin/env bash
case "$*" in
  "api repos/someone/theirs --jq .visibility") cat "$SHARED/seen" ;;
  "api repos/someone/theirs/actions/workflows/evolve-key.yml --jq .state") cat "$SHARED/state" ;;
  "workflow run evolve-key.yml -R someone/theirs -f key="*)
    printf '%s\n' "$@" | sed -n 's/^ticket=//p' > "$SHARED/started"
    ACTIONS_ID_TOKEN_REQUEST_URL="https://token.invalid/?a=b" ACTIONS_ID_TOKEN_REQUEST_TOKEN=asker \
      "$EVOLVE" connect "$(printf '%s\n' "$@" | sed -n 's/^key=//p')" 2>&1 | sed 's/^/connect\tConnect\t2026-01-01T00:00:00.0000000Z /' > "$SHARED/log"
    ;;
  "run list -R someone/theirs"*)
    printf '[{"databaseId": 6, "displayTitle": "evolve-key other", "status": "completed"}, {"databaseId": 7, "displayTitle": "evolve-key %s", "status": "completed"}]\n' \
      "$(cat "$SHARED/started")" | jq -r "${*: -1:1}"
    ;;
  "run view 7 -R someone/theirs --log") cat "$SHARED/log" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$OUT/bin/gh"
export EVOLVE EVOLVE_HOST="$OUT/host" EVOLVE_KEY_PACE=0
ask "$OUT/asked.problem"
printf 'public\n' > "$shared/seen"
ask "$OUT/asked.problem"
[ ! -e "$shared/started" ] && printf 'nothing was started\n'
printf 'active\n' > "$shared/state"
touch "$shared/closed"
ask "$OUT/asked.problem"
rm "$shared/closed"
answer "$(printf '{"schema": "evolve.find.1", "complete": false, "packages": [{"name": "plans", "source": "%s", "uses": []}, {"name": "faster", "source": "%s", "uses": []}, {"name": "../out", "source": "%s", "uses": []}]}' "$source" "$other" "$other")" 200
ask "$OUT/asked.problem"
[ "$(jq -r '.uses[]' "$shared/asked")" = "$(printf '%s plans.Limit\n' "$source" | sha256sum | cut -d' ' -f1)" ] && printf 'only the shared one arrived\n'
printf '(problem\n  (inputs (view Nat))\n  (params (n Nat))\n  (yield n Nat))\n' > "$OUT/open.problem"
printf '(log (bind n plans.cap))\n' > "$OUT/open.log"
ask "$OUT/open.problem"
ask "$OUT/open.problem" -l "$OUT/open.log"
printf '(log (pick (yield) finder_in_place.find_in_place))\n' > "$OUT/found.config"
EVOLVE_CONFIG="$OUT/found.config" EVOLVE_HOME="$OUT/found_home" EVOLVE_ENGINES="" ask "$OUT/open.problem" -l "$OUT/open.log"
rm -rf "$OUT/found.config" "$OUT/found_home" "$OUT/open.problem" "$OUT/open.log"
kept="$OUT/config/evolve/keys/shared.invalid/someone_theirs"
stat -c '%a' "$kept"
cut -d' ' -f1 "$kept" | sed -E 's/[0-9a-f]{64}/SECRET/'
grep -qF "$(cut -d' ' -f1 "$kept")" "$shared/log" "$shared/key" || printf 'the key itself stayed here\n'
rm "$shared/asked"
ask "$OUT/private.problem"
[ ! -e "$shared/asked" ] && printf 'nothing arrived\n'
printf 'other\n' > "$shared/key"
ask "$OUT/asked.problem"
sed -i 's/ .*/ 2020-01-01T00:00:00Z/' "$kept"
answer "$(printf '{"schema": "evolve.find.1", "packages": [{"name": "plans", "source": "%s", "uses": []}]}' "$source")" 200
ask "$OUT/asked.problem"
answer '{"schema": "evolve.find.1", "packages": []}' 200
ask "$OUT/asked.problem"
answer '{"error": "not_connected"}' 403
ask "$OUT/asked.problem"
answer '<html>' 200
ask "$OUT/asked.problem"
rm "$kept"
export ACTIONS_ID_TOKEN_REQUEST_URL="https://token.invalid/?a=b" ACTIONS_ID_TOKEN_REQUEST_TOKEN=asker
rm "$shared/started"
ask "$OUT/private.problem"
[ ! -e "$shared/started" ] && printf 'a job connects by itself\n'
"$EVOLVE" connect plans 2>&1
rm -rf "$shared" "$OUT/bin" "$OUT/mine" "$OUT/host" "$OUT/config" "$OUT/asked.problem" "$OUT/private.problem"
