shared="$OUT/shared"
rm -rf "$shared" "$OUT/bin" "$OUT/mine"
mkdir -p "$shared" "$OUT/bin" "$OUT/mine/plans/specs" "$OUT/mine/secret/specs"
cat > "$OUT/bin/curl" << 'EOF'
#!/usr/bin/env bash
case "${*: -1:1}" in
  https://shared.invalid/packages) cat "$SHARED/list" ;;
  "https://token.invalid/?a=b&audience=https://shared.invalid/find")
    grep -qx 'header = "Authorization: Bearer asker"' || exit 22
    printf '{"value": "signed"}\n'
    ;;
  https://shared.invalid/find)
    grep -qx 'header = "Authorization: Bearer signed"' || exit 22
    while [ "$1" != --data-raw ]; do shift; done
    printf '%s\n' "$2" > "$SHARED/asked"
    cat "$SHARED/answer"
    ;;
  *) exit 6 ;;
esac
EOF
chmod +x "$OUT/bin/curl"
export PATH="$OUT/bin:$PATH" SHARED="$shared" EVOLVE_SHARED=https://shared.invalid EVOLVE_LIBRARY="$OUT/mine"
unset ACTIONS_ID_TOKEN_REQUEST_URL ACTIONS_ID_TOKEN_REQUEST_TOKEN GITHUB_REPOSITORY
printf '(package plans\n  (use)\n  (mean Limit () (fn Nat Prop)))\n' > "$OUT/mine/plans/package.evolve"
printf 'abbrev pub Limit : ℕ → Type 0\n' > "$OUT/mine/plans/specs/Lib.antt"
source="$(cd "$OUT/mine/plans" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
printf 'about it\n' > "$OUT/mine/plans/README.md"
printf '(package secret\n  (use)\n  (mean Private () (fn Nat Prop)))\n' > "$OUT/mine/secret/package.evolve"
printf 'abbrev pub Private : ℕ → Type 0\n' > "$OUT/mine/secret/specs/Lib.antt"
other="$(printf other | sha256sum | cut -d' ' -f1)"
printf '{"packages": [{"name": "plans", "source": "%s"}]}\n' "$source" > "$shared/list"
printf '(problem\n  (inputs (view Nat))\n  (assume (plans.Limit view) (secret.Private view))\n  (yield view Nat))\n' > "$OUT/asked.problem"
printf '(problem\n  (inputs (view Nat))\n  (assume (secret.Private view))\n  (yield view Nat))\n' > "$OUT/private.problem"
ask() {
  "$EVOLVE" find -p "$1" 2>&1 | sed -E "s/[0-9a-f]{64}/IDENTITY/g; s|$OUT|OUT|g"
  printf 'status %s\n' "${PIPESTATUS[0]}"
}
ask "$OUT/asked.problem"
[ ! -e "$shared/asked" ] && printf 'nothing arrived\n'
export ACTIONS_ID_TOKEN_REQUEST_URL="https://token.invalid/?a=b" ACTIONS_ID_TOKEN_REQUEST_TOKEN=asker
printf '{"schema": "evolve.find.1", "packages": [{"name": "plans", "source": "%s", "uses": []}, {"name": "faster", "source": "%s", "uses": []}, {"name": "../out", "source": "%s", "uses": []}]}\n200' "$source" "$other" "$other" > "$shared/answer"
ask "$OUT/asked.problem"
[ "$(jq -r '.uses[]' "$shared/asked")" = "$(printf '%s plans.Limit\n' "$source" | sha256sum | cut -d' ' -f1)" ] && printf 'only the shared one arrived\n'
rm "$shared/asked"
ask "$OUT/private.problem"
[ ! -e "$shared/asked" ] && printf 'nothing arrived\n'
printf '{"error": "contributors_only"}\n403' > "$shared/answer"
ask "$OUT/asked.problem"
printf '<html>\n200' > "$shared/answer"
ask "$OUT/asked.problem"
unset ACTIONS_ID_TOKEN_REQUEST_URL ACTIONS_ID_TOKEN_REQUEST_TOKEN
git init -q "$OUT/host"
git -C "$OUT/host" remote add origin git@github.com:someone/theirs.git
printf 'library parts\n' > "$OUT/host/evolve.host"
cat > "$OUT/bin/gh" << 'EOF'
#!/usr/bin/env bash
case "$*" in
  "api repos/someone/theirs --jq .visibility") cat "$SHARED/seen" ;;
  "api repos/someone/theirs/actions/workflows/evolve-find.yml --jq .state") cat "$SHARED/state" ;;
  "workflow run evolve-find.yml -R someone/theirs -f identities="*) printf '%s\n' "$@" | sed -n 's/^identities=//p; s/^ticket=//p' > "$SHARED/started" ;;
  "run list -R someone/theirs"*)
    printf '[{"databaseId": 6, "displayTitle": "evolve-find other", "status": "completed"}, {"databaseId": 7, "displayTitle": "evolve-find %s", "status": "completed"}]\n' \
      "$(tail -n 1 "$SHARED/started")" | jq -r "${*: -1:1}"
    ;;
  "run view 7 -R someone/theirs --log") cat "$SHARED/log" ;;
  "run view 7 -R someone/theirs --json conclusion --jq .conclusion") cat "$SHARED/conclusion" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$OUT/bin/gh"
export EVOLVE_HOST="$OUT/host" EVOLVE_FIND_PACE=0
ask "$OUT/asked.problem"
printf 'public\n' > "$shared/seen"
ask "$OUT/asked.problem"
[ ! -e "$shared/started" ] && printf 'nothing was started\n'
printf 'active\n' > "$shared/state"
printf 'success\n' > "$shared/conclusion"
stamp=2026-01-01T00:00:00.0000000Z
{
  printf 'find\tAsk\t%s (found faster@%s)\n' "$stamp" "$other"
  printf 'find\tAsk\t%s (found plans@%s)\n' "$stamp" "$source"
  printf 'find\tAsk\t%s (found ../out@%s)\n' "$stamp" "$other"
} > "$shared/log"
ask "$OUT/asked.problem"
[ "$(head -n 1 "$shared/started")" = "$(printf '%s plans.Limit\n' "$source" | sha256sum | cut -d' ' -f1)" ] && printf 'only the shared one was asked about\n'
sed -i 1d "$shared/log"
ask "$OUT/asked.problem"
: > "$shared/log"
ask "$OUT/asked.problem"
printf 'failure\n' > "$shared/conclusion"
printf 'find\tAsk\t%s evolve: no answer today\n' "$stamp" > "$shared/log"
ask "$OUT/asked.problem"
"$EVOLVE" find "$other" plans 2>&1 | sed "s|$OUT|OUT|g"
rm -rf "$shared" "$OUT/bin" "$OUT/mine" "$OUT/host" "$OUT/asked.problem" "$OUT/private.problem"
