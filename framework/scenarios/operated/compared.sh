at="$OUT/compared"
rm -rf "$at"
mkdir -p "$at/bin" "$at/host/library/fresh" "$at/host/library/partly" "$at/config/evolve/keys/shared.invalid"
cat > "$at/bin/curl" << 'EOF'
#!/usr/bin/env bash
read -r line
bearer="${line#header = \"Authorization: Bearer }"
save="" into="" have=""
for ((n = 1; n < $#; n++)); do
  next=$((n + 1))
  case "${!n}" in -o) into="${!next}" ;; --etag-save) save="${!next}" ;; --etag-compare) have="$(cat "${!next}")" ;; esac
done
[ "${*: -1:1}" = https://shared.invalid/statements ] || exit 6
printf 'asked with %s, has %s\n' "${bearer%\"}" "${have:-nothing}" >> "$AT/asked"
[ ! -e "$AT/status" ] || { cat "$AT/status"; exit; }
[ "$have" != '"one"' ] || { printf 304; exit; }
cp "$AT/list" "$into"
printf '"one"' > "$save"
printf 200
EOF
chmod +x "$at/bin/curl"
printf 'library library\n' > "$at/host/evolve.host"
printf 'Apache-2.0\n' > "$at/host/library/SHARE"
printf '(package fresh\n  (use text)\n  (know doubled ((b Bytes)) () ((same (text.twice b) (text.join b b)))))\n' > "$at/host/library/fresh/package.evolve"
printf '(package partly\n  (use text)\n  (know doubled ((b Bytes)) () ((same (text.twice b) (text.join b b))))\n  (know other ((b Bytes)) () ((same (text.fold b) b))))\n' > "$at/host/library/partly/package.evolve"
git init -q "$at/host"
git -C "$at/host" remote add origin git@github.com:someone/theirs.git
mkdir -p "$at/site/theirs"
printf '(package theirs\n  (use text)\n  (know twice_joins ((x Bytes)) () ((same (text.twice x) (text.join x x)))))\n' > "$at/site/theirs/package.evolve"
identity="$("$EVOLVE" -L "$at/site" statements theirs | sed -n 2p | cut -d' ' -f1)"
printf 'evolve.statement.2\n%s theirs %s twice_joins\n' "$identity" "$(printf source | sha256sum | cut -d' ' -f1)" > "$at/list"
try() {
  printf '%s:\n' "$1"
  AT="$at" PATH="$at/bin:$PATH" EVOLVE_HOST="$at/host" EVOLVE_SHARED=https://shared.invalid XDG_CONFIG_HOME="$at/config" XDG_CACHE_HOME="$at/cache" \
    "$EVOLVE" admit "$2" 2>&1 | grep -E 'compared|shared' || printf 'nothing said about what is shared\n'
}
try 'without a key' fresh
printf 'mine 2999-01-01T00:00:00Z\n' > "$at/config/evolve/keys/shared.invalid/someone_theirs"
try 'a copy' fresh
try 'a copy, with the list kept' fresh
try 'one new statement' partly
printf 500 > "$at/status"
try 'no answer' fresh
printf 403 > "$at/status"
try 'does not share' fresh
rm "$at/status" "$at/cache/evolve/statements/shared.invalid/etag"
sed -i '1s/.*/evolve.statement.9/' "$at/list"
try 'another form' fresh
rm "$at/host/library/SHARE"
try 'without SHARE' fresh
cat "$at/asked"
rm -rf "$at"
