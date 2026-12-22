#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-trial.XXXXXX")"
failed=0
part="${1:-all}"
gate=.
if [ "$part" = all ]; then
  for part in lanes measured hosted drafts; do
    bash "${BASH_SOURCE[0]}" "$part" || failed=1
  done
  rm -rf "$trial"
  exit "$failed"
fi
export GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@example.invalid
export GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always

package() {
  mkdir -p "library/$1/specs"
  printf '(package %s\n  (use text)\n  (know %s ((x Bytes)) () ((same %s %s)))\n  (gain claim beyond %s (text.join)))\n' "$1" "$2" "$3" "$4" "$2" > "library/$1/package.evolve"
  {
    printf 'from Rattle.text.specs use fold, join, twice\n'
    printf 'from RattleGenerated.Prelude use List, ℕ, ◌≡◌\n'
    printf 'from std.Path use refl\n\n'
    printf 'pub %s : (x : List ℕ) → %s ≡ %s\n%s x = refl\n' "$2" "$5" "$6" "$2"
  } > "library/$1/specs/Lib.antt"
}

propose() {
  git checkout -q main
  git checkout -q -b "$1"
  shift
  "$@"
  git add -A
  git commit -q -m proposal
  git push -q "$trial/origin.git" HEAD
}

expect() {
  local branch="$1" paused="$2" status="$3" words="$4" target="${5:-main}" moves="${6:-}" head log
  head="$(git -C "$trial/origin.git" rev-parse "$branch")"
  rm -rf "$trial/work"
  git clone -q --recurse-submodules "$trial/origin.git" "$trial/work"
  log="$trial/$branch.log"
  rm -f "$trial/decision"
  (
    cd "$trial/work"
    export PATH="$trial/bin:$PATH" GITHUB_ACTIONS=true GITHUB_REPOSITORY=trial/trial
    export GITHUB_SERVER_URL=https://example.invalid RUNNER_TEMP="$trial" GH_TOKEN=trial
    export EVOLVE_ADMISSION_PAUSED="$paused" TRIAL="$trial" TRIAL_TARGET="$target"
    export TRIAL_PULL="$trial/pull" EVOLVE_ADMISSION_PACE=1 GITHUB_WORKFLOW_REF=trial/trial/.github/workflows/admit.yml@refs/heads/main
    printf '%s\n' "$head" > "$TRIAL_PULL"
    while :; do
      rm -f "$trial/again"
      bash "$gate/framework/admission/admit.sh" decide "$trial/decision" main 7 "${asked:-}"
      [ -z "$moves" ] || { git -C "$trial/origin.git" update-ref refs/heads/main "$moves"; moves=""; }
      git checkout -q --force --detach origin/main
      bash "$gate/framework/admission/admit.sh" publish "$trial/decision" main 1 || exit 1
      [ -e "$trial/again" ] || break
    done
  ) > "$log" 2>&1 && got=0 || got=$?
  if [ "$got" -eq "$status" ] && grep -q -- "$words" "$log"; then
    printf 'same     %s\n' "$branch"
  else
    printf 'DIFFERS  %s: status %s, wanted %s and "%s"\n' "$branch" "$got" "$status" "$words"
    tail -n 30 "$log"
    failed=1
  fi
}

mkdir -p "$trial/seed" "$trial/bin"
bash "$root/framework/scenarios/tree.sh" "$trial/seed"
rm -rf "$trial/seed/library/finder_in_place"
cd "$trial/seed"
git init -q -b main .
git add -A
git commit -q -m base
if [ "$part" = hosted ]; then
  gate=tools/evolve
  mkdir -p "$trial/host"
  cd "$trial/host"
  git init -q -b main .
  git submodule --quiet add "$trial/seed" tools/evolve
  mkdir -p packages contract
  cp -R "$root/framework/scenarios/candidates/library/plans" packages/
  cp "$root/framework/scenarios/candidates/problem" contract/plan
  git remote add origin git@github.com:trial/host.git
  tools/evolve/evolve init packages contract/plan > "$trial/init"
  git remote remove origin
  grep -q "lane.yml@$(git -C "$trial/seed" rev-parse HEAD)" .github/workflows/evolve.yml || { printf 'DIFFERS  init does not pin the workflow\n'; failed=1; }
  git add -A
  git commit -q -m base
fi
git clone -q --bare . "$trial/origin.git"
git clone -q "$trial/origin.git" "$trial/merge"

cat > "$trial/bin/gh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
case "$*" in
  *"--jq .base.ref")
    if [ -e "$TRIAL/decision" ]; then printf '%s\n' "$TRIAL_TARGET"; else printf 'main\n'; fi
    ;;
  *"--jq .user.login")
    cat "$TRIAL/author"
    ;;
  *"/permission "*)
    if grep -qx stranger "$TRIAL/author"; then printf 'read\n'; else printf 'write\n'; fi
    ;;
  *"--jq .head.sha")
    cat "$TRIAL_PULL"
    ;;
  *"/pulls?"*)
    cat "$TRIAL/waiting"
    ;;
  *"/7/comments?"*)
    cat "$TRIAL/said" 2> /dev/null || true
    ;;
  *"/comments?"*) ;;
  *"/comments "*)
    printf '%s\n' "$@" | sed -n '/^body=/,$p' >> "$TRIAL/said"
    ;;
  *"/dispatches "*)
    touch "$TRIAL/again"
    ;;
  *"/check-runs "*)
    printf '%s\n' "$@" | sed -n 's/^head_sha=//p' >> "$TRIAL/checked"
    ;;
  *"/update-branch "*)
    cd "$TRIAL/merge"
    git fetch -q "$TRIAL/origin.git" main
    git fetch -q "$TRIAL/origin.git" "$(cat "$TRIAL_PULL")"
    git checkout -q --detach FETCH_HEAD
    git merge -q --no-edit "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)" > /dev/null
    git push -q -f "$TRIAL/origin.git" HEAD:refs/pull/7/head
    git rev-parse HEAD > "$TRIAL_PULL"
    ;;
  *"/merge "*)
    head="$(printf '%s\n' "$@" | sed -n 's/^sha=//p')"
    [ "$(grep -cx "$head" "$TRIAL/checked")" -ge 2 ]
    cd "$TRIAL/merge"
    git fetch -q "$TRIAL/origin.git" main "$head"
    git merge-base --is-ancestor "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)" "$head"
    git checkout -q --detach "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)"
    git merge -q --squash "$head" > /dev/null
    git commit -q -m squash
    git push -q "$TRIAL/origin.git" HEAD:main
    git rev-parse HEAD
    ;;
esac
EOF
chmod +x "$trial/bin/gh"
cat > "$trial/bin/curl" <<'EOF'
#!/usr/bin/env bash
address="${!#}"
[ -e "$TRIAL/certified" ] || exit 22
printf '{"pass":%s,"commit":"%s"}\n' "$(cat "$TRIAL/certified")" "${address##*/}"
EOF
chmod +x "$trial/bin/curl"

adds() {
  package trial_adds twice_joins '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'
  mkdir -p library/trial_adds/gains
  cat > library/trial_adds/gains/Lib.antt << 'EOF'
from Rattle.text.specs use twice
from Rattle.text_facts.specs use Tight
from RattleGenerated.Prelude use List, [], ℕ, ◌∷◌, ◌≡◌
from std.Path use refl

abbrev pub claim-text-join : List ℕ → List ℕ → List ℕ
claim-text-join x y = []

pub claim-keeps-text_facts-join_keeps_tight : (x : List ℕ) → (y : List ℕ) → Tight x → Tight y → Tight (claim-text-join x y)
claim-keeps-text_facts-join_keeps_tight x y one two = refl

pub claim-fails : ((x : List ℕ) → twice x ≡ claim-text-join x x) → ⊥
claim-fails all = grind only (all [ 0 ])
EOF
}
silent() { adds; sed -i -e '/^  (gain /d' -e 's/^  (know .*/&)/' library/trial_adds/package.evolve; }
owing() { adds; rm -r library/trial_adds/gains; }
comments() { adds; printf '%s a remark\n' -- >> library/trial_adds/specs/Lib.antt; }
mixes() { adds; printf '\n' >> evolve; }
repeats() { package trial_repeats twice_twice '(text.twice x)' '(text.twice x)' 'twice x' 'twice x'; }
lies() { package trial_lies fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
helps() { package help fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
strays() { adds; mkdir -p library/trial_adds/src; printf 'stray\n' > library/trial_adds/src/payload.rt; }
shadows() { package evolve twice_joins '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'; }
restructures() {
  mkdir -p library/trial_at_least/specs
  printf '(package trial_at_least\n  (use order)\n  (recast again order.at_least () (order.at_most)))\n' > library/trial_at_least/package.evolve
  printf 'from RattleGenerated.Prelude use ℕ\n' > library/trial_at_least/specs/Lib.antt
}
copies_again() {
  copies
  mv library/finder_copy library/finder_again
  sed -i -e 's/finder_copy/finder_again/' -e 's/(use evolve)/(use evolve finder_in_place)/' library/finder_again/package.evolve
  sed -i 's/evolve::find_here(/finder_in_place::find_in_place(/' library/finder_again/src/lib.rt
}
folds() {
  mkdir -p library/fold_copy/src library/fold_copy/proofs
  printf '(package fold_copy\n  (use text)\n  (impl fold_again ((x Bytes)) () (text.fold x) Bytes total)\n  (gain copy faster fold_again fold))\n' > library/fold_copy/package.evolve
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.text.specs as of_text };\n\n'
    printf '#[total]\npub fn fold_again(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ of_text.fold x.now }\n{\n    text::fold_loop(x)\n}\n'
  } > library/fold_copy/src/lib.rt
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > library/fold_copy/proofs/Lib.antt
}
echoes() {
  mkdir -p library/echoes/specs
  printf '(package echoes\n  (use text)\n  (mean echo () (fn Bytes Bytes)))\n' > library/echoes/package.evolve
  {
    printf 'from Rattle.text.specs use clean\nfrom RattleGenerated.Prelude use List, ℕ, ◌++◌\n\n'
    printf 'abbrev pub echo : List ℕ → List ℕ\necho x = clean x ++ clean x\n'
  } > library/echoes/specs/Lib.antt
}
pieces() {
  mkdir -p library/pieces/specs library/pieces/src library/pieces/proofs
  printf '(package pieces\n  (draft)\n  (use echoes text)\n  (mean once () (fn Bytes Bytes))\n  (mean again () (fn Bytes Bytes))\n  (know split ((x Bytes)) () ((same (echoes.echo x) (again (once x)))))\n  (impl once_pass ((x Bytes)) () (once x) Bytes total)\n  (impl again_pass ((x Bytes)) () (again x) Bytes total))\n' > library/pieces/package.evolve
  {
    printf 'from Rattle.echoes.specs use echo\nfrom Rattle.text.specs use clean, twice\nfrom RattleGenerated.Prelude use List, refl, ℕ, ◌≡◌\n\n'
    printf 'abbrev pub once : List ℕ → List ℕ\nonce x = clean x\n\nabbrev pub again : List ℕ → List ℕ\nagain x = twice x\n\n'
    printf 'pub split : (x : List ℕ) → echo x ≡ again (once x)\nsplit x = refl\n'
  } > library/pieces/specs/Lib.antt
  {
    printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn once_pass(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.once x.now }\n{\n    text::clean_loop(x)\n}\n\n'
    printf '#[total]\npub fn again_pass(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.again x.now }\n{\n    text::twice_copy(x)\n}\n'
  } > library/pieces/src/lib.rt
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > library/pieces/proofs/Lib.antt
}
whole() {
  mkdir -p library/echo_whole/src library/echo_whole/proofs
  printf '(package echo_whole\n  (use echoes)\n  (build pieces)\n  (impl echo_run ((x Bytes)) () (echoes.echo x) Bytes total)\n  (gain new first echo_run))\n' > library/echo_whole/package.evolve
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.echoes.specs as of_echoes };\n\n'
    printf '#[total]\npub fn echo_run(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ of_echoes.echo x.now }\n{\n    pieces::again_pass(&pieces::once_pass(x))\n}\n'
  } > library/echo_whole/src/lib.rt
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > library/echo_whole/proofs/Lib.antt
}
composes() { pieces; whole; }
leans() { composes; sed -i -e '/^  (build /d' -e 's/(use echoes)/(use echoes pieces)/' library/echo_whole/package.evolve; }
idles() { composes; sed -i 's/pieces::again_pass(&pieces::once_pass(x))/text::twice_copy(\&text::clean_loop(x))/; ' library/echo_whole/src/lib.rt; sed -i 's/(use echoes)/(use echoes text)/' library/echo_whole/package.evolve; }
copies_draft() { pieces; mv library/pieces library/parts; sed -i 's/pieces/parts/' library/parts/package.evolve; }
drafted_lie() { pieces; sed -i 's/^again x = twice x/again x = x/' library/pieces/specs/Lib.antt; }
gains() { cp -R "$root/library/finder_in_place" library/; }
copies() {
  mkdir -p library/finder_copy/src library/finder_copy/proofs
  printf '(package finder_copy\n  (use evolve)\n  (impl find_again ((scene evolve.Scene) (subject evolve.Term)) () (evolve.find scene subject) evolve.Matches)\n  (gain copy faster find_again find))\n' > library/finder_copy/package.evolve
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.evolve.specs as of_evolve };\n\n'
    printf 'pub fn find_again(scene: &evolve::Scene, subject: &evolve::Term) -> evolve::Matches\n'
    printf '    ensures { result ≡ of_evolve.find scene.now subject.now }\n{\n    evolve::find_here(scene, subject)\n}\n'
  } > library/finder_copy/src/lib.rt
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > library/finder_copy/proofs/Lib.antt
}
steady() {
  mkdir -p packages/steady/specs packages/steady/proofs packages/steady/src packages/limits_more/specs
  printf '(package limits_more\n  (use plans)\n  (mean Even () (fn Nat Prop))\n  (know even_6 () () ((Even 6))))\n' > packages/limits_more/package.evolve
  {
    printf 'from RattleGenerated.Prelude use ℕ, ◌≡◌, refl\n\n'
    printf 'abbrev pub Even : ℕ → Type 0\nEven n = n ≡ 6\n\n'
    printf 'pub even_6 : Even 6\neven_6 = refl\n'
  } > packages/limits_more/specs/Lib.antt
  printf '(package steady\n  (use limits_more plans)\n  (mean keep () (fn Nat (fn Nat Nat)))\n  (know answers ((n Nat) (v Nat)) ((limits_more.Even n)) ((plans.Fits v (keep n v))))\n  (impl keep_pass ((n Nat) (v Nat)) ((limits_more.Even n)) (keep n v) Nat total))\n' > packages/steady/package.evolve
  {
    printf 'from Rattle.limits_more.specs use Even\nfrom Rattle.plans.specs use Fits\nfrom RattleGenerated.Prelude use ℕ\n\n'
    printf 'abbrev pub keep : ℕ → ℕ → ℕ\nkeep n v = n\n\n'
    printf 'pub answers : (n : ℕ) → (v : ℕ) → Even n → Fits v (keep n v)\nanswers n v even = grind (even)\n'
  } > packages/steady/specs/Lib.antt
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.limits_more.specs as of_limits };\n\n'
    printf '#[total]\npub fn keep_pass(n: &u64, v: &u64) -> u64\n    requires { of_limits.Even n.now }\n    ensures { result ≡ specs.keep n.now v.now }\n{\n    *n\n}\n'
  } > packages/steady/src/lib.rt
  cp packages/plans/proofs/Lib.antt packages/steady/proofs/
}
idle() {
  mkdir -p packages/idle/specs
  printf '(package idle\n  (use plans)\n  (mean Odd () (fn Nat Prop))\n  (know odd_5 () () ((Odd 5))))\n' > packages/idle/package.evolve
  printf 'from RattleGenerated.Prelude use ℕ, ◌≡◌, refl\n\nabbrev pub Odd : ℕ → Type 0\nOdd n = n ≡ 5\n\npub odd_5 : Odd 5\nodd_5 = refl\n' > packages/idle/specs/Lib.antt
}
rides() { steady; idle; }
overflows() {
  steady
  sed -i 's/(Even 6)/(Even 12)/' packages/limits_more/package.evolve
  sed -i 's/≡ 6/≡ 12/; s/Even 6/Even 12/' packages/limits_more/specs/Lib.antt
}
rewrites() { printf '(problem\n  (inputs (view Nat))\n  (yield view Nat))\n' > contract/plan; }
bumps() { git -C tools/evolve commit -q --allow-empty -m moved; }
if [ "$part" = hosted ]; then
  printf 'friend\n' > "$trial/author"
  before="$(git -C "$trial/origin.git" rev-parse main)"
  propose ridden rides
  propose idled idle
  propose false overflows
  propose rewritten rewrites
  propose served steady
  propose bumped bumps
  expect ridden false 0 'no contract needs idle'
  expect idled false 0 'no contract gains a candidate'
  expect false false 1 'refused'
  expect rewritten false 0 'contract/plan is changed, not added'
  expect bumped false 0 'tools/evolve is changed, not added'
  printf 'stranger\n' > "$trial/author"
  expect served false 0 'nothing was run'
  [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without an admission\n'; failed=1; }
  asked=asked
  export EVOLVE_CERTIFIER=https://example.invalid/certified
  expect served false 0 'has no certificate yet'
  printf 'false\n' > "$trial/certified"
  expect served false 0 'has no certificate yet'
  [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without a certificate\n'; failed=1; }
  printf 'true\n' > "$trial/certified"
  expect served false 0 'admitted as'
  git -C "$trial/origin.git" cat-file -e main:packages/steady/package.evolve || { printf 'DIFFERS  the admitted package is not on main\n'; failed=1; }
  rm -rf "$trial"
  exit "$failed"
fi
if [ "$part" = drafts ]; then
  git checkout -q main
  echoes
  git add -A
  git commit -q -m echoes
  git push -q "$trial/origin.git" main
  propose leaned leans
  propose idled idles
  propose false drafted_lie
  propose composed composes
  propose copied copies_draft
  before="$(git -C "$trial/origin.git" rev-parse main)"
  expect leaned false 1 'only-a-draft-can-use-a-draft'
  expect idled false 1 'nothing in it refers to pieces'
  expect false false 1 'refused'
  [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without an admission\n'; failed=1; }
  expect composed false 0 'admitted as'
  grep -q '(verified pieces draft)' "$trial/composed.log" && grep -q '(verified echo_whole)' "$trial/composed.log" || { printf 'DIFFERS  the draft is not told apart\n'; failed=1; }
  expect copied false 1 'is a copy of the draft pieces'
  rm -rf "$trial"
  exit "$failed"
fi
if [ "$part" = measured ]; then
  propose copied copies
  propose gained gains
  propose again copies_again
  propose folded folds
  expect copied false 0 'no gain shown finder_copy.find_again'
  expect gained false 0 'admitted as'
  expect folded false 0 'no gain shown fold_copy.fold_again'
  expect again false 0 'no gain shown finder_again.find_again'
  git -C "$trial/origin.git" cat-file -e main:library/finder_in_place/package.evolve \
    || { printf 'DIFFERS  the measured improvement is not on main\n'; failed=1; }
  rm -rf "$trial"
  exit "$failed"
fi
chosen() {
  (cd "$trial/work" && PATH="$trial/bin:$PATH" GITHUB_ACTIONS=true GITHUB_REPOSITORY=trial/trial TRIAL="$trial" \
    bash framework/admission/admit.sh pick "$trial/pulls" main "$1") | tr -d '\n'
}
propose restructured restructures
propose mixed mixes
propose commented comments
propose repeated repeats
propose false lies
propose unclaimed silent
propose unproved owing
propose helped helps
propose strayed strays
propose shadowed shadows
propose added adds

rm -f "$trial/said"
before="$(git -C "$trial/origin.git" rev-parse main)"
expect mixed false 0 'left for review'
mine="$(git -C "$trial/origin.git" rev-parse mixed)"
printf '7 %s\n' "$mine" > "$trial/waiting"
[ "$(chosen 4)" = '[]' ] || { printf 'DIFFERS  a decided head is taken again\n'; failed=1; }
printf '7 %040d\n8 %040d\n9 %040d\n' 1 2 3 > "$trial/waiting"
two='^\["[789]","[789]"\]$'
[[ "$(chosen 2)" =~ $two ]] || { printf 'DIFFERS  a round does not take two of three\n'; failed=1; }
printf 'same     picked\n'
expect commented false 1 'has a comment'
expect repeated false 0 'twice_twice known'
expect false false 1 'refused'
expect unclaimed false 0 'twice_joins unclaimed'
expect unproved false 1 'owes proofs of its gains'
expect helped false 1 'refused'
expect strayed false 0 'payload.rt is outside a library package'
expect shadowed false 0 'the package name evolve is reserved'
expect added true 0 'publication is paused'
expect added false 1 'no longer targets main' elsewhere
[ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without an admission\n'; failed=1; }
moved="$(git -C "$trial/origin.git" rev-parse repeated)"
expect added false 0 'admitted as' main "$moved"
expect restructured false 0 'admitted as'
git -C "$trial/origin.git" cat-file -e main:library/trial_adds/package.evolve || { printf 'DIFFERS  the admitted package is not on main\n'; failed=1; }
[ "$(git -C "$trial/origin.git" rev-parse main~2)" = "$moved" ] || { printf 'DIFFERS  the admission does not sit on the base that moved under it\n'; failed=1; }
rm -rf "$trial"
exit "$failed"
