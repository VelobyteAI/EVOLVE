#!/usr/bin/env bash
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
evolve="$here/../../../../evolve"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-lean-trial.XXXXXX")"
exec 7>&1
trap '[ -n "${done:-}" ] || { printf "the trial stopped after:\n"; tail -n 60 "$trial/reply" 2> /dev/null; } >&7; rm -rf "$trial"' EXIT
cp -R "$here/library" "$trial/library"
printf 'library library\nprover lean\n' > "$trial/evolve.host"
export EVOLVE_HOST="$trial"
printf 'engine   %s, with the finder in %s: %s\n' "$(sha256sum < "$("$evolve" build | tail -n 1)" | cut -c1-8)" "${EVOLVE_CONFIG:-evolve.config}" \
  "$(tr -s '[:space:]' ' ' < "${EVOLVE_CONFIG:-$(dirname "$evolve")/evolve.config}")"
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
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved words
  "$evolve" admit words word_facts evens | tail -n 3
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved
  mkdir "$trial/beside"
  for name in apart joined; do "$evolve" declare "$name" > /dev/null 2>&1; done
  mv "$trial/library/apart" "$trial/library/joined" "$trial/beside/"
  "$evolve" beside "$trial/own"
  EVOLVE_HOME="$trial/own" EVOLVE_LIBRARY="$trial/beside" "$evolve" admit apart joined 2>&1 | tail -n 1
  EVOLVE_LIBRARY="$trial/beside" EVOLVE_LEAN_DIR=/nowhere "$evolve" proved words joined
  programs="$EVOLVE_HOME/lean_programs"
  mkdir "$trial/own/whole"
  cp -a -H "$trial/own/lean_programs"/* "$trial/own/whole/"
  rm -r "$trial/own/lean_programs"
  mv "$trial/own/whole" "$trial/own/lean_programs"
  mv "$programs" "$trial/programs"
  mkdir -p "$programs/older" "$programs.taken/half"
  : > "$programs/older/made"
  "$evolve" take "$trial/own" apart &
  "$evolve" take "$trial/own" joined
  wait $!
  diff -r "$trial/programs" "$programs" && [ ! -e "$programs.taken" ] && printf 'two that take at once leave the programs of this prover, whole\n'
  EVOLVE_LIBRARY="$trial/beside" EVOLVE_LEAN_DIR=/nowhere "$evolve" proved joined
  "$evolve" take "$trial/own" evens 2>&1 | sed "s|$trial|TRIAL|"
  mv "$trial/beside/apart" "$trial/beside/joined" "$trial/library/"
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved words apart joined
  rm -r "$trial/library/apart" "$trial/library/joined"
  "$evolve" ask -p "$here/problem" offers
  "$evolve" ask -p "$here/problem" enable '(yield)' word_facts.low_fold 0 forth
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved evens
  mkdir "$trial/changed"
  cp -R "$(dirname "$evolve")"/{evolve,evolve.config,framework,library} "$trial/changed/"
  printf '\n# judged in another way\n' >> "$trial/changed/framework/provers/lean/rules.sh"
  EVOLVE_LEAN_DIR=/nowhere "$trial/changed/evolve" proved evens
  "$evolve" keep "$trial/kept" evens | sed 's/[0-9][0-9]*/N/'
  sed -i 's/Even (2 \* n)/Even (4 * n)/' "$trial/library/evens/Lib.lean"
  EVOLVE_LEAN_DIR=/nowhere "$evolve" ask --proved closure evens 2>&1 || true
  "$evolve" admit evens 2>&1 | grep -E '^evolve:|error' | sed 's/^.*error: //'
  for name in admits assumes claims strays borrows evaluates shouts; do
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
  "${within[@]}" "$(realpath "$evolve")" admit meddles 2>&1 | grep -vE 'warning|^$' | tail -n 4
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
judged() {
  local name="$1" line="$2"
  shift 2
  (
    cd "$trial/forged_$name"
    ulimit -c 0
    LEAN_ABORT_ON_PANIC=1 "${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}/bin/lean" --run "$here/../Judge.lean" "$@" > said 2>&1 || printf 'refused\n' >> said
    printf '%s: %s, %s\n' "$line" "$(tail -n 1 said)" "$(grep -v PANIC said | head -n 1)"
  ) >> "$trial/reply"
}
for case in "$here"/forged/*/; do
  name="$(basename "$case")"
  cp -R "$case" "$trial/forged_$name"
  package="$(sed -n '1s/^(package //p' "$case/package.evolve")"
  below="$(sed -nE 's/^  \(use ?(.*)\)$/\1/p' "$case/package.evolve")"
  mine="$(printf '%s package.evolve %s\n' "$package" "$below" | sed 's/ $//')"
  if [ "$name" = side_of_neighbour ]; then
    beside="$(sed -n '1s/^(package //p' "$case/beside.evolve") beside.evolve"
    for order in "alone:$mine" "after:$beside"$'\n'"$mine" "before:$mine"$'\n'"$beside"; do
      printf '%s\n' "${order#*:}" > "$trial/forged_$name/plan"
      judged "$name" "$name ${order%%:*}" -- --lake
    done
    continue
  fi
  {
    for used in $below; do printf '%s =\n' "$used"; done
    [ ! -f "$case/beside.evolve" ] || printf '%s beside.evolve\n' "$(sed -n '1s/^(package //p' "$case/beside.evolve")"
    printf '%s\n' "$mine"
  } > "$trial/forged_$name/plan"
  judged "$name" "$name"
done
mkdir -p "$trial/plain"
printf 'library library\nprover lean\ndefinitions plain\n' > "$trial/plain/evolve.host"
tried() {
  local name="$1" why="$2" text="$trial/plain/library/$1/Lib.lean" form="$trial/plain/library/$1/package.evolve"
  rm -rf "$trial/plain/library"
  cp -R "$here/plain" "$trial/plain/library"
  [ -z "${3:-}" ] || sed -i "$3" "$text"
  [ -z "${4:-}" ] || sed -i "$4" "$form"
  [ -z "${3:-}${4:-}" ] || ! diff -r "$here/plain/$name" "$trial/plain/library/$name" > /dev/null || printf 'this case changes nothing: '
  printf '%s: %s\n' "$why" "$(EVOLVE_HOST="$trial/plain" "$evolve" admit "$name" 2>&1 | grep -vE 'warning|lies in a repository|^$' | sed "s|$trial|TRIAL|g" | tail -n 2 | tr '\n' ' ')"
}
mkdir -p "$trial/swapped/library/least" "$trial/swapped/bin"
printf 'library library\nprover lean\n' > "$trial/swapped/evolve.host"
printf '(package least\n  (in lean)\n  (use)\n  (know low ((n Nat)) () ((le 0 n))))\n' > "$trial/swapped/library/least/package.evolve"
printf 'theorem least.low (n : Nat) : 0 ≤ n := sorry\n' > "$trial/swapped/unproved"
printf 'theorem least.low (n : Nat) : 0 ≤ n := n.zero_le\n' > "$trial/swapped/other"
cat > "$trial/swapped/bin/sha256sum" << 'EOF'
#!/usr/bin/env bash
/usr/bin/sha256sum "$@"
[[ -z "${SWAPPED:-}" || " $* " != *" Lib.lean "* ]] || cp "$SWAPPED/other" "$SWAPPED/library/least/Lib.lean"
EOF
chmod +x "$trial/swapped/bin/sha256sum"
{
  cp "$trial/swapped/unproved" "$trial/swapped/library/least/Lib.lean"
  printf 'a file that changes after it was counted: %s\n' "$(SWAPPED="$trial/swapped" PATH="$trial/swapped/bin:$PATH" EVOLVE_HOST="$trial/swapped" "$evolve" admit least 2>&1 | grep -v "lies in a repository" | grep -E '^evolve:|error' | head -n 1)"
  cp "$trial/swapped/other" "$trial/swapped/library/least/Lib.lean"
  EVOLVE_HOST="$trial/swapped" "$evolve" admit least 2>&1 | tail -n 1
  mkdir "$trial/swapped/library/above"
  printf 'import Evolve.least\ntheorem above.low (n : Nat) : 0 ≤ n := least.low n\n' > "$trial/swapped/library/above/Lib.lean"
  sed 's/^(package least/(package above/; s/(use)/(use least)/' "$trial/swapped/library/least/package.evolve" > "$trial/swapped/library/above/package.evolve"
  EVOLVE_HOST="$trial/swapped" "$evolve" admit above 2>&1 | tail -n 1
  cp -R "$trial/swapped/library" "$trial/swapped/kept"
  while IFS='|' read -r why change; do
    (cd "$trial/swapped/library/least" && eval "$change")
    printf '%s: %s\n' "$why" "$(EVOLVE_LEAN_DIR=/nowhere EVOLVE_HOST="$trial/swapped" "$evolve" proved least above 2>&1 | grep -v "lies in a repository" | sed "s|$trial|TRIAL|g" | tr '\n' ' ')"
    rm -rf "$trial/swapped/library"
    cp -R "$trial/swapped/kept" "$trial/swapped/library"
  done << 'EOF'
as it was proved|true
a definition added|printf 'def least.more : Nat := 1\n' >> Lib.lean
one byte changed|sed -i 's/n.zero_le/n.zero_lt/' Lib.lean
one byte of the form changed|sed -i 's/(le 0 n)/(le 1 n)/' package.evolve
a space added to the form|printf ' ' >> package.evolve
the file taken away|rm Lib.lean
a file added that nothing reads|printf 'x' > notes
as it was again|true
EOF
} >> "$trial/reply"
{
  liar="$trial/lies"
  mkdir -p "$liar/library/least" "$liar/library/above" "$liar/other"
  cp "$trial/swapped/evolve.host" "$liar/evolve.host"
  cp "$trial/swapped/library/least/package.evolve" "$liar/library/least/"
  cp "$trial/swapped/library/above"/* "$liar/library/above/"
  cp "$trial/swapped/unproved" "$liar/library/least/Lib.lean"
  cp "$trial/swapped/library/least/package.evolve" "$liar/other/"
  cp "$trial/swapped/other" "$liar/other/Lib.lean"
  EVOLVE_HOST="$liar" "$evolve" beside "$liar/home" 2> /dev/null
  ruled() {
    bash "$here/../rules.sh" "$1" "$liar" "$liar/home" "$liar/home/work/bazel-out/k8-fastbuild/bin" 2>&1 | grep -vE '^\(compiles|warning' | sed "s|$trial|TRIAL|g" | tail -n 1
  }
  counts() {
    EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" EVOLVE_LEAN_DIR="${1:-$EVOLVE_LEAN_DIR}" "$evolve" proved "${@:2}" 2>&1 | grep -v 'lies in a repository' | tr '\n' ' '
    printf '\n'
  }
  export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
  printf 'a script that has a claim without a proof judged: %s\n' "$(printf 'least\t%s\t\n' "$liar/library/least" | ruled settle)"
  printf 'one that names what a package rests on wrongly: %s\n' "$(printf 'above\t%s\tleast\n' "$liar/library/above" | ruled settle)"
  printf 'one that leaves it out: %s\n' "$(printf 'above\t%s\t\n' "$liar/library/above" | ruled settle)"
  printf 'one that shows another file under the name:%s\n' "$(printf 'least\t%s\t\n' "$liar/other" | ruled settle)"
  printf 'and then: %s\n' "$(counts /nowhere least above)"
  printf 'one with functions of its own: %s\n' "$(
    judge_lean() { printf '(verified least)\n'; }
    is_attested() { return 0; }
    grep() { return 0; }
    export -f judge_lean is_attested grep
    printf 'least\t%s\t\n' "$liar/library/least" | bash "$here/../rules.sh" settle "$liar" "$liar/home" "$liar/home/work/bazel-out/k8-fastbuild/bin" 2>&1 | command grep '^evolve:')"
  cp "$liar/other/Lib.lean" "$liar/library/least/Lib.lean"
  EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" "$evolve" admit least above 2>&1 | tail -n 2
  made="$liar/home/work/bazel-out/k8-fastbuild/bin/least/least"
  cp "$made.text" "$liar/kept"
  sed -i 's/^t /a /' "$made.text"
  printf 'a kept text that changed: %s\n' "$(counts /nowhere least above)"
  EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" "$evolve" admit least above 2>&1 | tail -n 2
  cmp -s "$made.text" "$liar/kept" && printf 'and it was made again\n'
  cp -R "$trial/changed" "$liar/changed"
  cp "$here"/../*.sh "$here"/../*.lean "$liar/changed/framework/provers/lean/"
  printf '\n-- another judge\n' >> "$liar/changed/framework/provers/lean/Judge.lean"
  printf 'another judge: %s\n' "$(EVOLVE_LEAN_DIR=/nowhere EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" "$liar/changed/evolve" proved least above 2>&1 | grep -v 'lies in a repository' | tr '\n' ' ')"
  touch -d 2001-01-01 "$made.olean"
  EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" "$liar/changed/evolve" admit least above 2>&1 | tail -n 2
  [ "$(stat -c %y "$made.olean" | cut -c1-4)" != 2001 ] || printf 'the compiled file was kept as it was\n'
  cmp -s "$made.text" "$liar/kept" && printf 'and the text is the same\n'
  cp "$trial/swapped/unproved" "$liar/library/least/Lib.lean"
  cp "$made".{text,olean,theorem} "$liar/library/least/"
  mkdir "$liar/library/least/written"
  cp "$made".{text,olean} "$liar/library/least/written/"
  printf 'least =\n' > "$liar/library/least/plan"
  printf 'a package that brings its compiled file, its text and a plan along: %s\n' "$(EVOLVE_HOST="$liar" EVOLVE_HOME="$liar/home" "$evolve" admit least 2>&1 | tail -n 1)"
} >> "$trial/reply" 2>&1
{
  limited="$trial/limited"
  mkdir -p "$limited"
  printf 'library library\nprover lean\nlemma 100\n' > "$limited/evolve.host"
  cp -R "$here/limited" "$limited/library"
  for name in failing lifting endless running printing hushed defined wrapped threaded helping fine; do
    printf 'under a limit, %s:\n' "$name"
    EVOLVE_HOST="$limited" "$evolve" admit "$name" 2> /dev/null | grep -E '^\((said|advice|verified)' | sed -nE 's/^\((verified [a-z]*)\)$/  \1/p; s/^\((advice).*/  \1/p; s/^\(said [a-z]*\) //p' \
      | while IFS= read -r line; do if [[ "$line" == "{"* ]]; then jq -r '"  " + (.refused // "holds") + " " + .lemma + (if .left then ", left: " + .left else "" end)' <<< "$line"; else printf '%s\n' "$line"; fi; done || true
  done
  EVOLVE_HOST="$limited" "$evolve" admit loud > "$trial/loud" 2> "$trial/loud.more" || true
  printf 'a loud one: %s bytes at most of its own, %s lines that could be taken for those of evolve\n' "$(($(stat -c %s "$trial/loud") / 1100000 * 1100000 + 1100000))" "$(grep -c '^(' "$trial/loud.more" || true)"
  grep '^evolve: ' "$trial/loud.more" | tail -n 2
  for code in 75 3 137; do
    sed "s/exit 75/exit $code/" "$here/limited/quitting/Lib.lean" > "$limited/library/quitting/Lib.lean"
    ended=0
    EVOLVE_HOST="$limited" "$evolve" admit quitting > /dev/null 2>&1 || ended="$?"
    printf 'a proof that ends its process with %s: %s\n' "$code" "$ended"
  done
  EVOLVE_HOST="$limited" "$evolve" admit chatty 2> "$trial/chatty" | grep '^(verified'
  printf 'it printed more than a megabyte, and this much is passed on: %s\n' "$(($(stat -c %s "$trial/chatty") / 1048576))"
} >> "$trial/reply" 2>&1
{
  tried rows "plain definitions"
  tried rows "a second definition in one line" 's/Nat := Nat.mul a b/Nat := 1def Nat.add (a b : Nat) : Nat := Nat.mul a b/'
  tried rows "an axiom in one line" 's/Nat := Nat.mul a b/Nat := 1axiom cheat : False/'
  while IFS= read -r line; do
    tried rows "$line" "s|^def total|$line\\n&|"
  done << 'EOF'
open Nat
export Nat (add)
variable (n : Nat)
set_option autoImplicit true
attribute [reducible] Nat.add
theorem more : True := trivial
instance : Add Nat := ⟨Nat.mul⟩
notation "Nat.add" => Nat.mul
macro "Nat.add" : term => `(Nat.mul)
private def hidden : Nat := 1
@[simp] def marked : Nat := 1
example : True := trivial
section
end rows namespace rows
def more : Nat := 1
universe u
EOF
  tried rows "a definition behind a remark" 's|^def times.*|def first : Nat := 0 def times (a b : Nat) : Nat := Nat.add a b def last : Nat := 0 /-\n&\ndef last -/|' 's/^  (mean times/  (mean first () Nat)\n&/; s/^  (mean total/  (mean last () Nat)\n&/'
  tried rows "two definitions in one line" '/^def times/{N;s/\n/ /}'
  tried rows "a definition in two lines" 's/^def total (a b : Nat) : Nat :=/&\n /'
  tried rows "a remark in a line" 's/Nat.mul a b/Nat.mul a \/- b -\/ b/'
  tried rows "a remark after a line" 's/Nat.mul a b/& -- b/'
  tried rows "a remark on its own" 's|^def total|-- b\n&|'
  tried rows "a name in quotes over two lines" 's/Nat.mul a b/(fun «q\ndef r : Nat := 1» => a) b/'
  tried rows "a name in quotes" 's/Nat.mul a b/(fun «a c» => a) b/'
  tried rows "a remark before all" '1i -- b'
  tried rows "a remark at the end" '$a -- b'
  tried rows "a proof as a value" 's/Nat.mul a b/by exact Nat.mul a b/'
  tried rows "an option inside a value" 's|Nat.mul a b|set_option maxRecDepth 100 in Nat.mul a b|'
  tried rows "a program as a value" 's|Nat.mul a b|by run_tac (do IO.FS.writeFile "/tmp/evolve-lean-was-here" "")|'
  tried rows "one that writes over its own compiled file" 's|Nat.mul a b|by_elab (do IO.FS.writeFile "written/rows.olean" "")|'
  tried rows "a match as a value" 's/Nat.mul a b/match a with | 0 => b | n + 1 => n/'
  tried rows "a helper below it" 's/Nat.mul a b/more where more : Nat := 1/'
  tried rows "without its type" 's/ : Nat := Nat.mul/ := Nat.mul/'
  tried rows "a name that nothing binds" 's/(a b : Nat) : Nat := Nat.mul a b/(a : Nat) (b : Fin k) : Nat := Nat.mul a a/'
  tried rows "an implicit parameter" 's/(a b : Nat) : Nat := Nat.mul/{a : Nat} (b : Nat) : Nat := Nat.mul/'
  tried rows "a parameter in the type" 's/(a b : Nat) : Nat := Nat.mul a b/(a : Nat) : Nat → Nat := Nat.mul a/'
  tried rows "another order" '/^def times/{h;d};/^def total/G'
  tried rows "one that is not declared" "" '/mean times/d'
  tried rows "a name of Lean" 's/times/id/' 's/times/id/'
  tried rows "an import that is no base" '1i import Lean'
  forges() {
    sed -i "$1" "$trial/compiles_wrongly/framework/provers/lean/Elaborate.lean"
    ! cmp -s "$here/../Elaborate.lean" "$trial/compiles_wrongly/framework/provers/lean/Elaborate.lean" || { printf 'nothing was forged by %s\n' "$1" >&2; exit 1; }
  }
  cp -R "$trial/lies/changed" "$trial/compiles_wrongly"
  cp "$here"/../*.lean "$trial/compiles_wrongly/framework/provers/lean/"
  forges 's/let text ← IO.FS.readFile file/let text := (← IO.FS.readFile file).replace "Nat.mul" "Nat.add"/'
  honest="$evolve" evolve="$trial/compiles_wrongly/evolve"
  tried rows "a compile step that puts another value under a name"
  cp "$here/../Elaborate.lean" "$trial/compiles_wrongly/framework/provers/lean/"
  forges 's/saved place env.mainModule data/saved place env.mainModule (← mkModuleData env)/'
  tried rows "a compiled file that holds something else than the text beside it"
  brings() {
    cp "$here/../Elaborate.lean" "$trial/compiles_wrongly/framework/provers/lean/"
    forges "s/← joined state.env beside/← joined (← brought state.env) beside/; s/^unsafe def main (args/def brought (env : Environment) : IO Environment := do\n  let .ok made := env.toKernelEnv.addDeclWithoutChecking ($2) | throw (IO.userError \"nothing was brought\")\n  return .ofKernelEnv made\n\n&/"
    tried few "$1"
  }
  evolve="$honest"
  tried few "a value that needs a proof"
  evolve="$trial/compiles_wrongly/evolve"
  few='((Name.mkSimple "few").str' true='mkConst ``True' proof='mkConst ``True.intro'
  brings "a false statement named like such a proof" ".thmDecl { name := $few \"last\").str \"_proof_7\", levelParams := [], type := mkConst \`\`False, value := $proof }"
  brings "an axiom named like such a proof" ".axiomDecl { name := $few \"last\").str \"_proof_7\", levelParams := [], type := $true, isUnsafe := false }"
  brings "a definition named like such a proof" ".defnDecl { name := $few \"last\").str \"_proof_7\", levelParams := [], type := mkConst \`\`Nat, value := mkNatLit 5, hints := .abbrev, safety := .safe }"
  brings "a true statement that its definition does not need" ".thmDecl { name := $few \"last\").str \"_proof_7\", levelParams := [], type := $true, value := $proof }"
  brings "such a proof without its definition" ".thmDecl { name := $few \"first\").str \"_proof_1\", levelParams := [], type := $true, value := $proof }"
  evolve="$honest"
  tried sums "a claim with a helper of its own"
  tried sums "a false claim beside names that hide" 's/^theorem swapped.*/def rows.total (a b : Nat) : Nat := 0\ntheorem swapped (a b : Nat) : rows.total a b = rows.total a a := rfl/' 's/(rows.total b a)/(rows.total a a)/'
  tried sums "a false claim beside an instance" 's/^theorem swapped.*/@[instance 5000] def every : HAdd Nat Nat Nat := ⟨fun _ _ => 0⟩\ntheorem swapped (a b : Nat) : a + b = 0 := rfl/' 's/(same .*/(same (add a b) 0))))/'
  tried sums "a claim about its own helper" 's/^theorem swapped.*/theorem swapped (a b : Nat) : helper a = helper a := rfl/' 's/(same .*/(same (helper a) (helper a)))))/'
  tried sums "a blank in the form that is no space" "" 's/(a Nat)/(a\xc2\xa0Nat)/'
  tried sums "a line that breaks after a bracket of the form" "" 's/(know swapped/(\n    know swapped/'
  tried sums "a tab in the form" "" 's/(a Nat)/(a\tNat)/'
  tried sums "a remark in the form" "" 's/^  (know/  ; (know\n&/'
  tried sums "two values with one name" 's/(a b : Nat) : rows.total a b = rows.total b a := Nat.add_comm a b/(a b : Nat) : rows.total b b = rows.total b b := rfl/' 's/((a Nat) (b Nat)) () ((same (rows.total a b) (rows.total b a)))/((b Nat) (b Nat)) () ((same (rows.total b b) (rows.total b b)))/'
  tried sums "a value named like the claim" 's/(a b : Nat) : rows.total a b = rows.total b a/(swapped b : Nat) : rows.total swapped b = rows.total b swapped/; s/Nat.add_comm a b/Nat.add_comm swapped b/' 's/(a Nat)/(swapped Nat)/; s/total a b/total swapped b/; s/total b a/total b swapped/'
  tried sums "a number written with a nought before it" 's/rows.total a b = rows.total b a := Nat.add_comm a b/rows.total a 7 = rows.total 7 a := Nat.add_comm a 7/' 's/total a b/total a 07/; s/total b a/total 7 a/'
  tried sums "definitions beside a claim" "" 's/^  (know/  (mean helper ((n Nat)) Nat)\n&/'
} >> "$trial/reply"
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
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved
  printf '\ntheorem more : True := trivial\n' >> "$EVOLVE_HOST/Chessy/Terms.lean"
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved
  "$evolve" admit moves 2>&1 | tail -n 1
  (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
  EVOLVE_LEAN_DIR=/nowhere "$evolve" proved
  "$evolve" admit moves 2>&1 | grep -E '^\((checks|verified)'
  for name in lean_base lean_programs; do
    cp -a "$EVOLVE_HOME/$name/$(ls "$EVOLVE_HOME/$name")" "$trial/left"
    mv "$trial/left" "$EVOLVE_HOME/$name/0"
  done
  printf 'with a leftover beside the base and one beside the programs: %s\n' "$(EVOLVE_LEAN_DIR=/nowhere "$evolve" proved moves)"
  "$evolve" beside "$trial/again"
  EVOLVE_HOME="$trial/again" "$evolve" admit squares moves 2>&1 | grep -E '^\((checks|compiles|verified)'
  "$evolve" take "$trial/again" squares moves
  printf 'and after a take: %s, %s folders for the base and the programs together\n' "$(EVOLVE_LEAN_DIR=/nowhere "$evolve" proved moves)" "$(ls "$EVOLVE_HOME"/lean_{base,programs} | grep -c '^[0-9a-f]')"
  "$evolve" beside "$trial/whole"
  rm "$trial/whole"/{stamps,work/bazel-out/k8-fastbuild/bin}/{squares,moves}
  EVOLVE_HOME="$trial/whole" "$evolve" admit squares moves > /dev/null 2>&1
  bash "$here/full.sh" "$evolve" "$trial/whole" "$trial/small" squares moves 2>&1
  bash "$here/crowded.sh" "$evolve" "$trial/whole" "$trial/crowded" moves 2>&1
  until="$((SECONDS + 1500))" round=0
  while [ "$SECONDS" -lt "$until" ]; do round=$((round + 1)); rm -rf "$trial/packed"*; code=0; bash "$here/unpacked.sh" "$evolve" "$trial/whole" "$trial/packed" squares moves 2>&1 || code="$?"; printf 'round %s ended with %s after %s s\n' "$round" "$code" "$SECONDS"; done
  bash "$here/lent.sh" "$evolve" "$trial/whole" "$trial/lent" moves 2>&1
  bash "$here/answers.sh" "$evolve" "$EVOLVE_HOST" 2>&1
  EVOLVE_LEAN_DIR="$lean" bash "$here/reached.sh" "$trial/reached" 2>&1
  printf 'definitions plain\n' >> "$EVOLVE_HOST/evolve.host"
  mkdir "$EVOLVE_HOST/library/seats"
  printf 'import Chessy.Rules\n\nnoncomputable section\n\nnamespace seats\n\ndef pair (n : Nat) : Nat := n + n\n\nend seats\n' > "$EVOLVE_HOST/library/seats/Lib.lean"
  printf '(package seats\n  (in lean)\n  (use)\n  (mean pair ((n Nat)) Nat))\n' > "$EVOLVE_HOST/library/seats/package.evolve"
  "$evolve" admit seats 2>&1 | grep -E '^\((checks|verified)'
  cp "$EVOLVE_HOST/Chessy/Rules.lean" "$trial/rules"
  for line in 'local macro "mine" : tactic => `(tactic| rfl)' 'instance loud : HAdd Nat Nat Nat := ⟨fun a _ => a⟩' 'instance _hidden : HAdd Nat Nat Nat := ⟨fun a _ => a⟩' \
    'attribute [default_instance 2000] instPowNat' 'export Nat (add)' 'infixl:65 " +++ " => Nat.add'; do
    { cat "$trial/rules"; printf '\n%s\n' "$line"; } > "$EVOLVE_HOST/Chessy/Rules.lean"
    (cd "$EVOLVE_HOST" && lake build) > /dev/null 2>&1
    printf 'a base with %s: %s\n' "$line" "$("$evolve" admit seats 2>&1 | grep -E '^\(verified|only:')"
  done
} >> "$trial/reply" || true
done=1
sed -i '/^(proves /d; /^(compiles the programs /d' "$trial/reply"
if [ "${1:-}" = --record ]; then
  cp "$trial/reply" "$here/reply"
elif diff "$here/reply" "$trial/reply"; then
  printf 'same     lean\n'
else
  exit 1
fi
[ -n "${EVOLVE_TRUST_LEAN:-}" ] || [ ! -e /tmp/evolve-lean-was-here ] || { printf 'DIFFERS  a package reached outside its sandbox\n'; exit 1; }
