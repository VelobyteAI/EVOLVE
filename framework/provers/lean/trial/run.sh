#!/usr/bin/env bash
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
evolve="$here/../../../../evolve"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-lean-trial.XXXXXX")"
trap '[ -n "${done:-}" ] || { printf "the trial stopped after:\n"; tail -n 60 "$trial/reply" 2> /dev/null; }; rm -rf "$trial"' EXIT
cp -R "$here/library" "$trial/library"
printf 'library library\nprover lean\n' > "$trial/evolve.host"
export EVOLVE_HOST="$trial"
[ -e "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}" ] || "$evolve" toolchain "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}" > /dev/null
source "$here/../../../scenarios/inside.sh"
stay_inside "$trial/inside"
{
  for name in words word_facts evens; do
    "$evolve" declare "$name" 2>&1 | sed "s|$trial|TRIAL|"
    sed 's/^/  /' "$trial/library/$name/package.evolve"
  done
  first="$("$evolve" statements word_facts)"
  sed 1q <<< "$first"
  tail -n 1 <<< "$first"
  printf '\n-- another version\n' >> "$trial/library/words/Lib.lean"
  second="$("$evolve" statements word_facts)"
  [ "$(sed -n 2p <<< "$first")" = "$(sed -n 2p <<< "$second")" ] || printf 'a statement over other definitions is another\n'
  cp "$here/library/words/Lib.lean" "$trial/library/words/Lib.lean"
  "$evolve" admit words word_facts evens | tail -n 3
  "$evolve" ask -p "$here/problem" offers
  "$evolve" ask -p "$here/problem" enable '(yield)' word_facts.low_fold 0 forth
  "$evolve" keep "$trial/kept" evens | sed 's/[0-9][0-9]*/N/'
  sed -i 's/Even (2 \* n)/Even (4 * n)/' "$trial/library/evens/Lib.lean"
  "$evolve" admit evens 2>&1 | grep -E '^evolve:|error' | sed 's/^.*error: //'
  for name in admits assumes claims strays borrows evaluates; do
    cp -R "$here/wrong/$name" "$trial/library/"
    "$evolve" admit "$name" 2>&1 | grep -vE 'warning|^$' | tail -n 2 || true
    rm -r "$trial/library/$name"
  done
  cp "$here/library/evens/Lib.lean" "$trial/library/evens/Lib.lean"
  git -C "$trial" init -q -b main
  git -C "$trial" config user.name trial
  git -C "$trial" config user.email trial@example.invalid
  mkdir "$trial/contract"
  cp "$here/problem" "$trial/contract/plan"
  printf 'contract contract/plan\n' >> "$trial/evolve.host"
  git -C "$trial" add evolve.host contract library/words
  git -C "$trial" commit -q -m base
  git -C "$trial" add library/word_facts library/evens
  git -C "$trial" commit -q -m more
  "$evolve" lane HEAD^ HEAD
  "$evolve" admit --eligible word_facts evens
  sdk="$(cd "${EVOLVE_SDK_DIR:-$HOME/.local/share/evolve/toolchain}" && pwd -P)" scratch="$trial/scratch" prover_settings=(EVOLVE_LEAN_DIR)
  export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
  mkdir -p "$scratch/tmp"
  "$evolve" keep "$scratch/proofs" > /dev/null
  source "$here/../../../admission/sandbox.sh"
  cp -R "$here/wrong/meddles" "$trial/library/"
  cd "$trial"
  within=(sandbox --ro-bind "$(cd "$here/../../../.." && pwd -P)" "$(cd "$here/../../../.." && pwd -P)")
  "${within[@]}" "$(realpath "$evolve")" kept "$scratch/proofs" > /dev/null
  sed -i 's/fold x = x/fold x = id x/' library/word_facts/Lib.lean
  "${within[@]}" "$(realpath "$evolve")" admit word_facts 2>&1 | tail -n 1
  "${within[@]}" "$(realpath "$evolve")" admit meddles 2>&1 | grep -vE 'warning|^$' | tail -n 3
  mkdir -p "$trial/bin" "$trial/site" "$trial/config/evolve/keys/shared.invalid"
  git -C "$trial" remote add origin https://github.com/someone/theirs.git
  printf 'mine 2999-01-01T00:00:00Z\n' > "$trial/config/evolve/keys/shared.invalid/someone_theirs"
  source="$(cd "$trial/library/words" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
  jq -n --rawfile declared "$trial/library/words/package.evolve" --rawfile text "$trial/library/words/Lib.lean" \
    '{files: {"package.evolve": $declared, "Lib.lean": $text}}' > "$trial/site/$source"
  jq -n --arg source "$source" --arg prover lean --rawfile declared "$trial/library/words/package.evolve" \
    '($declared | capture("^\\(package (?<name>[a-z0-9_]+)").name) as $name
      | {packages: [{$name, $source, uses: [], $prover}, {$name, source: ("0" * 64), uses: []}]}' > "$trial/site/list"
  cat > "$trial/bin/curl" << 'EOF'
#!/usr/bin/env bash
if [ "${*: -2}" = "-K -" ]; then
  into="$(sed -n 's/^output = "\(.*\)"$/\1/p')"
  cp "$SITE/$WORDS" "$into"
else
  cat "$SITE/list"
  printf '\n200'
fi
EOF
  chmod +x "$trial/bin/curl"
  (
    export PATH="$trial/bin:$PATH" SITE="$trial/site" WORDS="$source" EVOLVE_SHARED=https://shared.invalid XDG_CONFIG_HOME="$trial/config"
    "$evolve" fetch "$trial/other" | sed "s/$source/SOURCE/"
    mv "$trial/library/words" "$trial/words_aside"
    mv "$trial/library" "$trial/library_aside"
    "$evolve" fetch "$trial/other" words 2>&1 | sed "s/$source/SOURCE/"
    mv "$trial/library_aside" "$trial/library"
    mv "$trial/words_aside" "$trial/library/words"
    ls "$trial/other/words"
  )
  "$evolve" realize -p "$here/problem" made "$trial/made" 2>&1 || true
} > "$trial/reply" || true
for case in "$here"/forged/*/; do
  name="$(basename "$case")"
  cp -R "$case" "$trial/forged_$name"
  package="$(sed -n '1s/^(package //p' "$case/package.evolve")"
  below="$(sed -nE 's/^  \(use ?(.*)\)$/\1/p' "$case/package.evolve")"
  { for used in $below; do printf '%s =\n' "$used"; done; printf '%s package.evolve %s\n' "$package" "$below" | sed 's/ $//'; } > "$trial/forged_$name/plan"
  (
    cd "$trial/forged_$name"
    ulimit -c 0
    LEAN_ABORT_ON_PANIC=1 "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}/bin/lean" --run "$here/../Judge.lean" > said 2>&1 || printf 'refused\n' >> said
    printf '%s: %s, %s\n' "$name" "$(tail -n 1 said)" "$(grep -v PANIC said | head -n 1)"
  ) >> "$trial/reply"
done
made="$trial/project/.lake/build/lib"
mkdir -p "$made/Evolve"
for name in words evens; do cp "$("$evolve" artifacts "$name")/$name.olean" "$made/Evolve/$name.olean"; done
(cd "$trial/project" && LEAN_PATH="$made" "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}/bin/lean" --run "$here/../Report.lean" --recheck Evolve.evens) \
  | jq -r 'def said: if length == 0 then "nothing" else join(" ") end; if .name then "\(.line) \(.kind) \(.name) uses \(.uses | said), rests on \(.axioms | said)" else "\(.local_modules | join(" ")), checked again \(.rechecked_by_the_kernel)" end' >> "$trial/reply"
lean="$(cd "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}" && pwd -P)"
export PATH="$lean/bin:$PATH" GIT_CONFIG_GLOBAL="$trial/git" LAKE_NO_CACHE=1
git config --global user.name trial
git config --global user.email trial@example.invalid
for place in imported project; do
  cp -R "$here/lake/$place" "$trial/lake_$place"
  "$lean/bin/lean" --version | sed -E 's/.*version ([^,]*),.*/leanprover\/lean4:v\1/' > "$trial/lake_$place/lean-toolchain"
done
git -C "$trial/lake_imported" init -q -b main
git -C "$trial/lake_imported" add -A
git -C "$trial/lake_imported" commit -q -m imported
sed -i "s|PLACE|$trial/lake_imported|" "$trial/lake_project/lakefile.toml"
git -C "$trial/lake_project" init -q -b main
(cd "$trial/lake_project" && lake build) > "$trial/built" 2>&1 || { cat "$trial/built"; exit 1; }
{
  export EVOLVE_HOST="$trial/lake_project"
  for name in squares moves; do
    "$evolve" declare "$name" 2>&1 | sed "s|$trial|TRIAL|"
    sed 's/^/  /' "$EVOLVE_HOST/library/$name/package.evolve"
  done
  "$evolve" admit squares moves 2>&1 | tail -n 2
  sed -i 's/^import Boards$/import Chessy.Rules/' "$EVOLVE_HOST/library/moves/Lib.lean"
  "$evolve" admit moves 2>&1 | tail -n 1
  printf 'base Chessy.Rules\n' >> "$EVOLVE_HOST/evolve.host"
  "$evolve" admit moves 2>&1 | grep -E '^\((checks|verified)'
  "$evolve" admit moves 2>&1 | grep -E '^\((checks|verified)'
  sed -i 's/^import Chessy.Rules$/import Chessy/' "$EVOLVE_HOST/library/moves/Lib.lean"
  "$evolve" admit moves 2>&1 | tail -n 1
  sed -i 's/^import Chessy$/import Chessy.Rules/' "$EVOLVE_HOST/library/moves/Lib.lean"
  printf '\ntheorem later : True := trivial\n' >> "$EVOLVE_HOST/Chessy.lean"
  (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
  "$evolve" admit moves 2>&1 | grep -E '^\((checks|verified)'
  printf '\ntheorem more : True := trivial\n' >> "$EVOLVE_HOST/Chessy/Terms.lean"
  (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
  "$evolve" admit moves 2>&1 | grep -E '^\((checks|verified)'
} >> "$trial/reply" || true
done=1
sed -i '/^(proves /d' "$trial/reply"
if [ "${1:-}" = --record ]; then
  cp "$trial/reply" "$here/reply"
elif diff "$here/reply" "$trial/reply"; then
  printf 'same     lean\n'
else
  exit 1
fi
[ -n "${EVOLVE_TRUST_LEAN:-}" ] || [ ! -e /tmp/evolve-lean-was-here ] || { printf 'DIFFERS  a package reached outside its sandbox\n'; exit 1; }
