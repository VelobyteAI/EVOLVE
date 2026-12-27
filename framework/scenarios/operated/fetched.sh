here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
shared="$OUT/shared"
rm -rf "$shared" "$OUT/bin" "$OUT/mine"
mkdir -p "$shared/packages" "$OUT/bin"
cat > "$OUT/bin/curl" << 'EOF'
#!/usr/bin/env bash
if [ "${*: -2}" = "-K -" ]; then
  read -r line && [ "$line" = 'header = "Authorization: Bearer evolve_mine"' ] || exit 22
  while read -r word _ address && read -r _ _ into; do
    address="${address#\"https://shared.invalid/}"
    into="${into#\"}"
    [ "$word" = url ] && cp "$SHARED/${address%\"}" "${into%\"}" || exit 22
  done
  exit 0
fi
[ "${*: -1:1}" = https://shared.invalid/packages ] && grep -qx 'header = "Authorization: Bearer evolve_mine"' && cat "$SHARED/packages/index" && printf '\n200'
EOF
chmod +x "$OUT/bin/curl"
export PATH="$OUT/bin:$PATH" SHARED="$shared" EVOLVE_SHARED=https://shared.invalid EVOLVE_HOST="$OUT/host" XDG_CONFIG_HOME="$OUT/config"
git init -q "$OUT/host"
git -C "$OUT/host" remote add origin https://github.com/someone/theirs.git
printf 'library parts\n' > "$OUT/host/evolve.host"
mkdir -p "$OUT/config/evolve/keys/shared.invalid"
printf 'evolve_mine 2999-01-01T00:00:00Z\n' > "$OUT/config/evolve/keys/shared.invalid/someone_theirs"
share() {
  local dir="$1" name="$2" source
  source="$(cd "$dir" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
  (cd "$dir" && find . -type f -printf '%P\n' | while IFS= read -r path; do jq -n --arg path "$path" --rawfile text "$path" '{($path): $text}'; done) \
    | jq -s --arg name "$name" --arg source "$source" '{name: $name, source: $source, files: add}' > "$shared/packages/$source"
  jq -n --arg name "$name" --arg source "$source" --argjson uses "${3:-[]}" '{name: $name, source: $source, uses: $uses}' >> "$shared/entries"
  jq -s '{packages: (. + [{name: "leaning", source: ("0" * 64), prover: "lean"}])}' "$shared/entries" > "$shared/packages/index"
  last="$source"
}
roomy() {
  rm -rf "$OUT/roomy"
  mkdir -p "$OUT/roomy/specs"
  printf '(package roomy\n  (use plans)\n  (know %s () () ((plans.Limit %s))))\n' "$1" "$2" > "$OUT/roomy/package.evolve"
  printf 'from Rattle.plans.specs use Limit, limit_2\n\npub %s : Limit %s\n%s = limit_2\n' "$1" "$2" "$1" > "$OUT/roomy/specs/Lib.antt"
}
hidden() { sed -E "s/[0-9a-f]{64}/SOURCE/g; s|$OUT|OUT|g"; }
share "$here/../candidates/library/plans" plans
plans="[{\"name\": \"plans\", \"source\": \"$last\"}]"
roomy two 2
share "$OUT/roomy" roomy "$plans"
"$EVOLVE" fetch "$OUT/mine" | hidden
"$EVOLVE" fetch "$OUT/mine" roomy 2>&1 | hidden
"$EVOLVE" fetch "$OUT/mine" roomy plans 2>&1 | hidden
diff -r "$OUT/mine/plans" "$here/../candidates/library/plans" && printf 'the same files\n'
"$EVOLVE" fetch "$OUT/read" roomy --unproved 2>&1 | hidden
"$EVOLVE" fetch "$OUT/read" roomy --unproved 2>&1 | hidden
ls "$OUT/read"
rm -rf "$OUT/read"
roomy three 3
share "$OUT/roomy" roomy "$plans"
wrong="$last"
rm -rf "$OUT/mine/roomy"
"$EVOLVE" fetch "$OUT/mine" roomy 2>&1 | hidden | LC_ALL=C sort
"$EVOLVE" fetch "$OUT/mine" "roomy@$wrong" 2>&1 | grep -oE 'refused crate .*|^evolve: not .*' | hidden
sed -i 's/limit_2/limit_4/' "$shared/packages/$wrong"
"$EVOLVE" fetch "$OUT/mine" "roomy@$wrong" 2>&1 | hidden
jq '.files["../out"] = "x"' "$shared/packages/$wrong" > "$shared/changed"
mv "$shared/changed" "$shared/packages/$wrong"
"$EVOLVE" fetch "$OUT/mine" "roomy@$wrong" 2>&1 | hidden
"$EVOLVE" fetch "$OUT/mine" nobody 2>&1 | hidden
ls "$OUT/mine"
rm -rf "$shared" "$OUT/bin" "$OUT/mine" "$OUT/roomy" "$OUT/host" "$OUT/config"
