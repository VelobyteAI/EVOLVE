#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-trial.XXXXXX")"
failed=0
export GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@example.invalid
export GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null

package() {
  mkdir -p "library/$1/specs"
  printf '(package %s\n  (use text)\n  (know %s ((x Bytes)) () ((same %s %s))))\n' "$1" "$2" "$3" "$4" > "library/$1/package.evolve"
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
  local branch="$1" paused="$2" status="$3" words="$4" target="${5:-main}" head log
  head="$(git -C "$trial/origin.git" rev-parse "$branch")"
  rm -rf "$trial/work"
  git clone -q "$trial/origin.git" "$trial/work"
  log="$trial/$branch.log"
  (
    cd "$trial/work"
    export PATH="$trial/bin:$PATH" GITHUB_ACTIONS=true GITHUB_REPOSITORY=trial/trial
    export GITHUB_SERVER_URL=https://example.invalid RUNNER_TEMP="$trial" GH_TOKEN=trial
    export EVOLVE_ADMISSION_PAUSED="$paused" TRIAL="$trial" TRIAL_TARGET="$target"
    bash framework/admission/admit.sh 7 "$head" main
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
cp -R "$root/evolve" "$root/framework" "$root/library" "$root/.github" "$trial/seed/"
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
    printf '%s\n' "$TRIAL_TARGET"
    ;;
  *"/merge "*)
    head="$(printf '%s\n' "$@" | sed -n 's/^sha=//p')"
    cd "$TRIAL/merge"
    git fetch -q "$TRIAL/origin.git" main "$head"
    git checkout -q --detach "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)"
    git merge -q --squash "$head" > /dev/null
    git commit -q -m squash
    git push -q "$TRIAL/origin.git" HEAD:main
    git rev-parse HEAD
    ;;
esac
EOF
chmod +x "$trial/bin/gh"

adds() { package trial_adds twice_joins '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'; }
mixes() { adds; printf '\n' >> evolve; }
repeats() { package trial_repeats twice_twice '(text.twice x)' '(text.twice x)' 'twice x' 'twice x'; }
lies() { package trial_lies fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
helps() { package help fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
strays() { adds; mkdir -p library/trial_adds/src; printf 'stray\n' > library/trial_adds/src/payload.rt; }
shadows() { package evolve twice_joins '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'; }
propose mixed mixes
propose repeated repeats
propose false lies
propose helped helps
propose strayed strays
propose shadowed shadows
propose added adds

before="$(git -C "$trial/origin.git" rev-parse main)"
expect mixed false 0 'left for review'
expect repeated false 0 'twice_twice known'
expect false false 1 'refused'
expect helped false 1 'refused'
expect strayed false 0 'payload.rt is outside a library package'
expect shadowed false 0 'the package name evolve is reserved'
expect added true 0 'publication is paused'
expect added false 1 'no longer targets main' elsewhere
[ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without an admission\n'; failed=1; }
moved="$(git -C "$trial/origin.git" rev-parse repeated)"
(sleep 10 && git -C "$trial/origin.git" update-ref refs/heads/main "$moved" "$before") &
expect added false 0 'admitted as'
wait
git -C "$trial/origin.git" cat-file -e main:library/trial_adds/package.evolve || { printf 'DIFFERS  the admitted package is not on main\n'; failed=1; }
[ "$(git -C "$trial/origin.git" rev-parse main^)" = "$moved" ] || { printf 'DIFFERS  the admission does not sit on the base that moved under it\n'; failed=1; }
rm -rf "$trial"
exit "$failed"
