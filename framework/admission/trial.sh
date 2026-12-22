#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-trial.XXXXXX")"
failed=0
part="${1:-all}"
export GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@example.invalid
export GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null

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
  git clone -q "$trial/origin.git" "$trial/work"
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
      bash framework/admission/admit.sh decide "$trial/decision" main 7
      [ -z "$moves" ] || { git -C "$trial/origin.git" update-ref refs/heads/main "$moves"; moves=""; }
      git checkout -q --force --detach origin/main
      bash framework/admission/admit.sh publish "$trial/decision" main 1 || exit 1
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
git clone -q --bare . "$trial/origin.git"
git clone -q "$trial/origin.git" "$trial/merge"

cat > "$trial/bin/gh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
case "$*" in
  *"--jq .base.ref")
    if [ -e "$TRIAL/decision" ]; then printf '%s\n' "$TRIAL_TARGET"; else printf 'main\n'; fi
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
if [ "$part" = all ] || [ "$part" = measured ]; then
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
fi
if [ "$part" = measured ]; then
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
