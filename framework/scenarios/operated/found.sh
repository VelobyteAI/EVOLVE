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
rm -rf "$shared" "$OUT/bin" "$OUT/mine" "$OUT/asked.problem" "$OUT/private.problem"
