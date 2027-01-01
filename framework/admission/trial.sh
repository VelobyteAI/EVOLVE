#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-trial.XXXXXX")"
failed=0
part="${1:-all}"
gate=.
if [ "$part" = all ]; then
  for part in lanes measured configured hosted raced; do
    bash "${BASH_SOURCE[0]}" "$part" || failed=1
  done
  rm -rf "$trial"
  exit "$failed"
fi
source "$root/framework/scenarios/inside.sh"
stay_inside "$trial/inside"
export GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@example.invalid
export GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always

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

pose() {
  export PATH="$trial/bin:$PATH" GITHUB_ACTIONS=true GITHUB_REPOSITORY=trial/trial
  export GITHUB_SERVER_URL=https://example.invalid RUNNER_TEMP="$trial" GH_TOKEN=trial
  export EVOLVE_ADMISSION_PAUSED="$1" TRIAL="$trial" TRIAL_TARGET="$2"
  export TRIAL_BRANCH="${branch:-}" TRIAL_PULL="$trial/pull" EVOLVE_ADMISSION_PACE=1 GITHUB_WORKFLOW_REF=trial/trial/.github/workflows/admit.yml@refs/heads/main
}

withdraw() {
  local how="$1" words="$2" before
  before="$(git -C "$trial/origin.git" rev-parse main)"
  grep -q '^verdict verified$' "$trial/decision" || { printf 'DIFFERS  %s: nothing verified to withdraw\n' "$how"; failed=1; return 0; }
  rm -f "$trial/asked" "$trial/again"
  if (cd "$trial/work" && pose false "$how" && bash "$gate/framework/admission/admit.sh" publish "$trial/decision" main 1) > "$trial/$how.log" 2>&1 \
    && grep -q -- "$words" "$trial/$how.log" && [ ! -e "$trial/again" ] && [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ]; then
    printf 'same     %s\n' "$how"
  else
    printf 'DIFFERS  %s: wanted "%s" and nothing merged\n' "$how" "$words"
    tail -n 30 "$trial/$how.log"
    failed=1
  fi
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
    pose "$paused" "$target"
    printf '%s\n' "$head" > "$TRIAL_PULL"
    for round in 1 2 3 4 5 6; do
      rm -f "$trial/again"
      bash "$gate/framework/admission/admit.sh" decide "$trial/decision" main 7 "${asked:-}"
      cd "$trial"
      rm -rf "$trial/work"
      git clone -q --recurse-submodules "$trial/origin.git" "$trial/work"
      cd "$trial/work"
      [ -z "$moves" ] || { git -C "$trial/origin.git" update-ref refs/heads/main "$moves"; moves=""; }
      bash "$gate/framework/admission/admit.sh" publish "$trial/decision" main "$round" || exit 1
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

chance() {
  local said attempt
  for attempt in 1 2 3; do
    said="$(expect "$@")"
    [[ "$said" != same* ]] && grep -q '(not better)' "$trial/$1.log" || break
  done
  printf '%s\n' "$said"
  [[ "$said" == same* ]] || failed=1
}

mkdir -p "$trial/seed" "$trial/bin"
bash "$root/framework/scenarios/tree.sh" "$trial/seed"
[ "$part" = configured ] || rm -rf "$trial/seed/library/finder_in_place"
cd "$trial/seed"
mkdir -p library/hasher/specs
printf '(package hasher\n  (use text)\n  (mean digest () (fn Bytes Bytes)))\n' > library/hasher/package.evolve
printf 'from Rattle.text.specs use twice\nfrom RattleGenerated.Prelude use List, ℕ\n\nabbrev pub digest : List ℕ → List ℕ\ndigest x = twice (twice x)\n' > library/hasher/specs/Lib.antt
git init -q -b main .
git add -A
git commit -q -m base
if [ "$part" = hosted ] || [ "$part" = raced ]; then
  gate=tools/evolve
  mkdir -p "$trial/host"
  cd "$trial/host"
  git init -q -b main .
  git submodule --quiet add "$trial/seed" tools/evolve
  mkdir -p packages contract
  cp -R "$root/framework/scenarios/candidates/library/plans" packages/
  cp "$root/framework/scenarios/candidates/problem" contract/plan
  cp -R "$root"/framework/scenarios/promised/library/* packages/
  sed 's/(t table.Table))/(t table.Table) (most Nat))/' "$root/framework/scenarios/promised/problem" > contract/whole
  git remote add origin git@github.com:trial/host.git
  tools/evolve/evolve init packages contract/plan contract/whole > "$trial/init"
  grep -q "graphide.yml@$(git -C "$trial/seed" rev-parse HEAD)" .github/workflows/graphide.yml || { printf 'DIFFERS  init does not connect a new project\n'; failed=1; }
  grep -q 'packages that you contribute are shared publicly under Apache-2.0' "$trial/init" || { printf 'DIFFERS  init does not say that packages are shared\n'; failed=1; }
  sed -i -E 's/(graphide\.yml@).*/\10000000000000000000000000000000000000000/' .github/workflows/graphide.yml
  tools/evolve/evolve init packages > /dev/null
  grep -q "graphide.yml@$(git -C "$trial/seed" rev-parse HEAD)" .github/workflows/graphide.yml || { printf 'DIFFERS  init does not move the workflow of graphide\n'; failed=1; }
  rm .github/workflows/graphide.yml
  tools/evolve/evolve init packages > /dev/null
  [ ! -e .github/workflows/graphide.yml ] || { printf 'DIFFERS  init connects a project again that left\n'; failed=1; }
  git remote remove origin
  if [ "$part" = raced ]; then
    printf '(log (bind choice (plans.plan 4 3 view)))\n' > contract/plan.log
    cp contract/plan.log contract/advised.log
    cat > contract/cost << 'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "$2" =~ ^[0-9]+$ ]] && [ -f "$1/crates/plan/src/lib.rt" ] && [ -f "$1/record" ]
read -r limit room < <(sed -nE 's/.*plans\.plan ([0-9]+) ([0-9]+) .*/\1 \2/p' "$1/log")
[ "$room" -ne 1 ]
printf '%s\n' "$((limit * 100))"
[ "$room" -ne 8 ] || printf 'another answer\n'
EOF
    chmod +x contract/cost
    printf 'run contract/plan contract/plan.log contract/cost 30\nrun contract/plan contract/advised.log contract/cost advisory\n' >> evolve.host
  fi
  [ "$(EVOLVE_HOST="" tools/evolve/evolve host library)" = library ] && [ "$(tools/evolve/evolve host library)" = packages ] || { printf 'DIFFERS  a host that is left out is found again\n'; failed=1; }
  grep -q "lane.yml@$(git -C "$trial/seed" rev-parse HEAD)" .github/workflows/evolve.yml || { printf 'DIFFERS  init does not pin the workflow\n'; failed=1; }
  grep -qxF '        run: tools/evolve/evolve connect "$KEY"' .github/workflows/evolve-key.yml || { printf 'DIFFERS  init does not write what connects a machine\n'; failed=1; }
  cmp -s tools/evolve/framework/admission/start.yml .github/workflows/evolve-start.yml || { printf 'DIFFERS  init does not write what starts a decision\n'; failed=1; }
  git add -A
  git commit -q -m base
fi
git clone -q --bare . "$trial/origin.git"
git clone -q "$trial/origin.git" "$trial/merge"
if [ "$part" != hosted ] && [ "$part" != raced ]; then
  printf '#!/usr/bin/env bash\n[ "$1" != refs/heads/main ] || [ -n "${TRIAL_MERGES:-}" ] || { echo "changes go through a pull request"; exit 1; }\n' > "$trial/origin.git/hooks/update"
  chmod +x "$trial/origin.git/hooks/update"
fi

cat > "$trial/bin/gh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
case "$*" in
  *"| @tsv")
    [ -e "$TRIAL/decision" ] || TRIAL_TARGET=main
    case "$TRIAL_TARGET" in
      closed) printf 'closed\tfalse\tmain\n' ;;
      draft) printf 'open\ttrue\tmain\n' ;;
      late)
        if [ -e "$TRIAL/asked" ]; then printf 'open\ttrue\tmain\n'; else printf 'open\tfalse\tmain\n'; fi
        touch "$TRIAL/asked"
        ;;
      *) printf 'open\tfalse\t%s\n' "$TRIAL_TARGET" ;;
    esac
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
  *"--jq .merged")
    printf 'true\n'
    ;;
  *".head.ref")
    printf '%s %s\n' "$(cat "$TRIAL/source" 2> /dev/null || printf trial/trial)" "$TRIAL_BRANCH"
    ;;
  *"--jq length")
    if [ -e "$TRIAL/stacked" ] && [[ "$*" == *" base=$TRIAL_BRANCH "* ]]; then printf '1\n'; else printf '0\n'; fi
    ;;
  *"--jq .node_id")
    printf 'node\n'
    ;;
  *graphql*)
    printf '%s\n' "$@" | sed -n -e 's/^name=//p' -e 's/^head=//p' | paste -sd ' ' >> "$TRIAL/cleared"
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
    git push -q "$TRIAL/origin.git" "HEAD:refs/heads/$TRIAL_BRANCH"
    git rev-parse HEAD > "$TRIAL_PULL"
    ;;
  *"/merge "*)
    [ -x "$TRIAL/origin.git/hooks/update" ] || { echo "merged in two steps where one push would do" >&2; exit 1; }
    head="$(printf '%s\n' "$@" | sed -n 's/^sha=//p')"
    [ "$(grep -cx "$head" "$TRIAL/checked")" -ge 2 ]
    cd "$TRIAL/merge"
    git fetch -q "$TRIAL/origin.git" main "$head"
    git merge-base --is-ancestor "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)" "$head"
    git checkout -q --detach "$(git ls-remote "$TRIAL/origin.git" refs/heads/main | cut -f1)"
    git merge -q --squash "$head" > /dev/null
    git commit -q -m squash
    TRIAL_MERGES=1 git push -q "$TRIAL/origin.git" HEAD:main
    printf '%s\n' "$@" | sed -n '/^commit_title=/,/^--jq$/p' | sed -e 's/^commit_title=//' -e 's/^commit_message=//' -e '/^-f$/d' -e '/^--jq$/d' > "$TRIAL/message"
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
}
silent() {
  adds
  sed -i 's/((x Bytes)) () (/((x Bytes)) ((text_facts.Tight x)) (/; s/(use text)/(use text text_facts)/' library/trial_adds/package.evolve
  sed -i -e '/^from std.Path/a from Rattle.text_facts.specs use Tight' -e 's/→ twice x/→ Tight x → twice x/' -e 's/^twice_joins x =/twice_joins x _ =/' library/trial_adds/specs/Lib.antt
}
comments() { adds; printf '%s a remark\n' -- >> library/trial_adds/specs/Lib.antt; }
mixes() { adds; printf '\n' >> evolve; }
repeats() { package trial_repeats twice_twice '(text.twice x)' '(text.twice x)' 'twice x' 'twice x'; }
lies() { package trial_lies fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
helps() { package help fold_twice '(text.fold x)' '(text.twice x)' 'fold x' 'twice x'; }
hushes() {
  mkdir -p library/hushed/specs
  printf '(package hushed\n  (use text untold)\n  (mean gone () (fn Bytes untold.Untold))\n  (know clean_gone ((x Bytes)) () ((same (gone (text.clean x)) (gone x)))))\n' > library/hushed/package.evolve
  {
    printf 'from Rattle.text.specs use clean\nfrom Rattle.untold.specs use Untold, untold\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌, refl\n\n'
    printf 'abbrev pub gone : List ℕ → Untold\ngone x = untold\n\npub clean_gone : (x : List ℕ) → gone (clean x) ≡ gone x\nclean_gone x = refl\n'
  } > library/hushed/specs/Lib.antt
}
strays() { adds; printf 'stray\n' > library/trial_adds/payload.rt; }
loosens() { adds; mkdir -p library/trial_adds/src; printf 'stray\n' > library/trial_adds/src/payload.rt; }
shadows() { package evolve twice_joins '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'; }
computes() {
  mkdir -p "library/$1/src" "library/$1/proofs" "library/$1/case"
  printf '(package %s\n  (use text%s)\n  (impl run ((x Bytes)) () (%s.%s x) Bytes total))\n' "$1" "$2" "$3" "$4" > "library/$1/package.evolve"
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.%s.specs as of_given };\n\n#[total]\npub fn run(x: &Vec<u8>) -> Vec<u8>\n' "$3"
    printf '    ensures { result ≡ of_given.%s x.now }\n{\n    %s\n}\n' "$4" "$5"
  } > "library/$1/src/lib.rt"
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > "library/$1/proofs/Lib.antt"
  printf '(problem\n  (inputs (input Bytes))\n  (yield (%s.%s input) Bytes)\n  (promise total))\n' "$3" "$4" > "library/$1/case/problem"
  printf '(log (pick (yield) %s.run))\n' "$1" > "library/$1/case/log"
}
opens() { computes digester ' hasher' hasher digest 'text::twice_copy(&text::twice_copy(x))'; }
pieced() {
  mkdir -p library/pieces/specs library/pieces/src library/pieces/proofs library/pieced/specs
  splits
  mv library/halved/src/lib.rt library/pieces/src/lib.rt
  mv library/halved/proofs/Lib.antt library/pieces/proofs/Lib.antt
  rm -r library/halved
  printf '(package pieces\n  (use text)\n  (mean keep () (fn Bytes Bytes))\n  (mean both () (fn Bytes (fn Bytes Bytes)))\n  (impl keep_run ((x Bytes)) () (keep x) Bytes total)\n  (impl both_run ((x Bytes) (y Bytes)) () (both x y) Bytes total))\n' > library/pieces/package.evolve
  {
    printf 'from Rattle.text.specs use join\nfrom RattleGenerated.Prelude use List, ℕ\n\n'
    printf 'abbrev pub keep : List ℕ → List ℕ\nkeep x = x\n\nabbrev pub both : List ℕ → List ℕ → List ℕ\nboth x y = join x y\n'
  } > library/pieces/specs/Lib.antt
  printf '(package pieced\n  (use pieces text)\n  (know twice_pieces ((x Bytes)) () ((same (text.twice x) (pieces.both x (pieces.keep x))))))\n' > library/pieced/package.evolve
  {
    printf 'from Rattle.pieces.specs use both, keep\nfrom Rattle.text.specs use twice\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌, refl\n\n'
    printf 'pub twice_pieces : (x : List ℕ) → twice x ≡ both x (keep x)\ntwice_pieces x = refl\n'
  } > library/pieced/specs/Lib.antt
}
padded() {
  splits
  mkdir -p library/padding/specs
  printf '(package padding\n  (use text)\n  (mean Same () (fn Bytes Prop)))\n' > library/padding/package.evolve
  printf 'from RattleGenerated.Prelude use List, ℕ, ◌≡◌\n\nabbrev pub Same : List ℕ → Type 0\nSame x = x ≡ x\n' > library/padding/specs/Lib.antt
}
carried() {
  selfish
  rm -r library/talk
  package carrier twice_carried '(text.twice x)' '(text.join x x)' 'twice x' 'join x x'
  printf '(package carrier\n  (use text words)\n  (know twice_carried ((x Bytes)) () ((same (text.twice x) (text.join x x))))\n  (know tied ((x Bytes)) () ((same (words.one x) (words.other x)))))\n' > library/carrier/package.evolve
  sed -i '1i from Rattle.words.specs use one, other' library/carrier/specs/Lib.antt
  printf '\npub tied : (x : List ℕ) → one x ≡ other x\ntied x = refl\n' >> library/carrier/specs/Lib.antt
}
cased() {
  computes once '' text twice 'text::twice_copy(x)'
  rm -r library/once/case
  mkdir -p library/once/specs library/whole/specs library/whole/case
  printf '(package once\n  (use text)\n  (mean once () (fn Bytes Bytes))\n  (impl run ((x Bytes)) () (once x) Bytes total))\n' > library/once/package.evolve
  printf 'from Rattle.text.specs use twice\nfrom RattleGenerated.Prelude use List, ℕ\n\nabbrev pub once : List ℕ → List ℕ\nonce x = twice x\n' > library/once/specs/Lib.antt
  printf '(package whole\n  (use hasher once text_facts)\n  (know digest_once ((x Bytes)) ((text_facts.Tight x)) ((same (hasher.digest x) (once.once (once.once x))))))\n' > library/whole/package.evolve
  {
    printf 'from Rattle.hasher.specs use digest\nfrom Rattle.once.specs use once\nfrom Rattle.text_facts.specs use Tight\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌, refl\n\n'
    printf 'pub digest_once : (x : List ℕ) → Tight x → digest x ≡ once (once x)\ndigest_once x _ = refl\n'
  } > library/whole/specs/Lib.antt
  printf '(problem\n  (inputs (input Bytes))\n  (assume (text_facts.Tight input))\n  (yield (hasher.digest input) Bytes)\n  (promise total))\n' > library/whole/case/problem
  printf '(log (rewrite (yield) whole.digest_once 0 forth) (pick (yield) once.run))\n' > library/whole/case/log
}
cased_and_split() {
  cased
  splits
  mkdir -p library/whole/src library/whole/proofs
  mv library/halved/src/lib.rt library/whole/src/lib.rt
  mv library/halved/proofs/Lib.antt library/whole/proofs/Lib.antt
  sed -i -e 's/(use hasher once text_facts)/(use hasher once text text_facts)/' -e '$d' library/whole/package.evolve
  printf '  (know digest_once ((x Bytes)) ((text_facts.Tight x)) ((same (hasher.digest x) (once.once (once.once x)))))\n' >> library/whole/package.evolve
  sed -n '3,$p' library/halved/package.evolve >> library/whole/package.evolve
  sed -i -e '/^from RattleGenerated.Prelude use/d' -e '/^from std.Path use refl$/d' library/halved/specs/Lib.antt
  { grep '^from' library/halved/specs/Lib.antt; cat library/whole/specs/Lib.antt; grep -v '^from' library/halved/specs/Lib.antt; } > library/whole/joined
  mv library/whole/joined library/whole/specs/Lib.antt
  rm -r library/halved
}
selfish() {
  mkdir -p library/words/specs library/talk/specs
  printf '(package words\n  (use text)\n  (mean one () (fn Bytes Bytes))\n  (mean other () (fn Bytes Bytes)))\n' > library/words/package.evolve
  printf 'from RattleGenerated.Prelude use List, ℕ\n\nabbrev pub one : List ℕ → List ℕ\none x = x\n\nabbrev pub other : List ℕ → List ℕ\nother x = x\n' > library/words/specs/Lib.antt
  printf '(package talk\n  (use words)\n  (know one_other ((x Bytes)) () ((same (words.one x) (words.other x)))))\n' > library/talk/package.evolve
  printf 'from Rattle.words.specs use one, other\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌, refl\n\npub one_other : (x : List ℕ) → one x ≡ other x\none_other x = refl\n' > library/talk/specs/Lib.antt
}
crowds() {
  computes folder '' text fold 'text::fold_loop(x)'
  cp -r library/folder library/folder_beside
  sed -i -e 's/package folder/package folder_beside/' -e 's/(impl run/(impl walk/' library/folder_beside/package.evolve
  sed -i 's/pub fn run/pub fn walk/' library/folder_beside/src/lib.rt
  sed -i 's/folder\.run/folder_beside.walk/' library/folder_beside/case/log
}
rivals() {
  opens
  computes digester_beside ' hasher' hasher digest 'text::twice_copy(&text::twice_copy(&x.clone()))'
}
opened() { computes folder '' text fold 'text::fold_loop(x)'; }
splits() {
  computes halved '' text twice 'x.clone()'
  rm -r library/halved/case
  mkdir -p library/halved/specs
  printf '(package halved\n  (use text)\n  (mean keep () (fn Bytes Bytes))\n  (mean both () (fn Bytes (fn Bytes Bytes)))\n  (know twice_halves ((x Bytes)) () ((same (text.twice x) (both x (keep x)))))\n  (impl keep_run ((x Bytes)) () (keep x) Bytes total)\n  (impl both_run ((x Bytes) (y Bytes)) () (both x y) Bytes total))\n' > library/halved/package.evolve
  {
    printf 'from Rattle.text.specs use join, twice\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌\nfrom std.Path use refl\n\n'
    printf 'abbrev pub keep : List ℕ → List ℕ\nkeep x = x\n\nabbrev pub both : List ℕ → List ℕ → List ℕ\nboth x y = join x y\n\n'
    printf 'pub twice_halves : (x : List ℕ) → twice x ≡ both x (keep x)\ntwice_halves x = refl\n'
  } > library/halved/specs/Lib.antt
  {
    printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn keep_run(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.keep x.now }\n{\n    x.clone()\n}\n\n'
    printf '#[total]\npub fn both_run(x: &Vec<u8>, y: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.both x.now y.now }\n{\n    text::join_copy(x, y)\n}\n'
  } > library/halved/src/lib.rt
}
idles() {
  computes nop '' text twice 'x.clone()'
  rm -r library/nop/case
  mkdir -p library/nop/specs
  printf '(package nop\n  (use text)\n  (mean pass () (fn Bytes Bytes))\n  (know clean_passes ((x Bytes)) () ((same (text.clean x) (pass (text.fold (text.squeeze x))))))\n  (impl pass_run ((x Bytes)) () (pass x) Bytes total))\n' > library/nop/package.evolve
  {
    printf 'from Rattle.text.specs use clean, fold, squeeze\nfrom Rattle.text_parts.specs use clean_splits\nfrom RattleGenerated.Prelude use List, ℕ, ◌≡◌\n\n'
    printf 'abbrev pub pass : List ℕ → List ℕ\npass x = x\n\npub clean_passes : (x : List ℕ) → clean x ≡ pass (fold (squeeze x))\nclean_passes x = clean_splits x\n'
  } > library/nop/specs/Lib.antt
  sed -i 's/(use text)/(use text text_parts)/' library/nop/package.evolve
  printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn pass_run(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ specs.pass x.now }\n{\n    x.clone()\n}\n' > library/nop/src/lib.rt
}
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
  sed -i 's/finder_copy/finder_again/' library/finder_again/case/log
}
renames() {
  cp -R "$root/library/finder_in_place" library/finder_twin
  sed -i -e 's/finder_in_place/finder_twin/g' -e 's/find_in_place/find_twin/g' library/finder_twin/package.evolve library/finder_twin/src/lib.rt library/finder_twin/proofs/*.antt library/finder_twin/case/log
}
folds() {
  mkdir -p library/fold_copy/src library/fold_copy/proofs
  printf '(package fold_copy\n  (use text)\n  (impl fold_again ((x Bytes)) () (text.fold x) Bytes total))\n' > library/fold_copy/package.evolve
  {
    printf '#![targets("x86_64-linux")]\n\nghost { use Rattle.text.specs as of_text };\n\n'
    printf '#[total]\npub fn fold_again(x: &Vec<u8>) -> Vec<u8>\n    ensures { result ≡ of_text.fold x.now }\n{\n    text::fold_loop(x)\n}\n'
  } > library/fold_copy/src/lib.rt
  printf 'from RattleGenerated.Prelude use ThisTarget\nmod proofs ⦃this_target : ThisTarget⦄ where\n\npub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n' > library/fold_copy/proofs/Lib.antt
}
gains() { cp -R "$root/library/finder_in_place" library/; }
copies() {
  mkdir -p library/finder_copy/src library/finder_copy/proofs
  printf '(package finder_copy\n  (use evolve)\n  (impl find_again ((scene evolve.Scene) (subject evolve.Term)) () (evolve.find scene subject) evolve.Matches))\n' > library/finder_copy/package.evolve
  mkdir -p library/finder_copy/case
  printf '(log (pick (yield) finder_copy.find_again))\n' > library/finder_copy/case/log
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
early() {
  mkdir -p packages/early/specs
  printf '(package early\n  (use plans)\n  (mean Three () (fn Nat Prop))\n  (know three_3 () () ((Three 3))))\n' > packages/early/package.evolve
  printf 'from RattleGenerated.Prelude use ℕ, ◌≡◌, refl\n\nabbrev pub Three : ℕ → Type 0\nThree n = n ≡ 3\n\npub three_3 : Three 3\nthree_3 = refl\n' > packages/early/specs/Lib.antt
}
notes() { printf 'notes\n' > notes; }
unrelated() {
  notes
  printf 'about plans\n' > packages/plans/README.md
  printf '\n' >> packages/idle/specs/Lib.antt
}
related() { printf '\n' >> packages/halves/specs/Lib.antt; }
opens_to_all() { printf 'author *\n' >> evolve.host; }
idle() {
  mkdir -p packages/idle/specs
  printf '(package idle\n  (use plans)\n  (mean Odd () (fn Nat Prop))\n  (know odd_5 () () ((Odd 5))))\n' > packages/idle/package.evolve
  printf 'from RattleGenerated.Prelude use ℕ, ◌≡◌, refl\n\nabbrev pub Odd : ℕ → Type 0\nOdd n = n ≡ 5\n\npub odd_5 : Odd 5\nodd_5 = refl\n' > packages/idle/specs/Lib.antt
}
shows_use() {
  mkdir -p "packages/$1/specs" "packages/$1/proofs" "packages/$1/src" "packages/$1/case"
  printf '(package %s\n  (use)\n  (mean kept () (fn Nat Nat))\n  (impl kept_pass ((n Nat)) () (kept n) Nat total))\n' "$1" > "packages/$1/package.evolve"
  printf 'from RattleGenerated.Prelude use ℕ\n\nabbrev pub kept : ℕ → ℕ\nkept n = n\n' > "packages/$1/specs/Lib.antt"
  printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn kept_pass(n: &u64) -> u64\n    ensures { result ≡ specs.kept n.now }\n{\n    *n\n}\n' > "packages/$1/src/lib.rt"
  cp packages/plans/proofs/Lib.antt "packages/$1/proofs/"
  printf '(problem\n  (inputs (view Nat))\n  (yield (%s.kept view) Nat)\n  (promise total))\n' "$1" > "packages/$1/case/problem"
  printf '(log (pick (yield) %s.%s))\n' "$1" "$2" > "packages/$1/case/log"
}
part() {
  mkdir -p packages/quiet/specs packages/quiet/src packages/quiet/proofs
  printf '(package quiet\n  (use halves machine terms)\n  (mean quiet () machine.Machine)\n  (know quiet_backs ((m terms.Terms)) () ((halves.Back m quiet)))\n  (impl quiet_open () () quiet machine.Machine total))\n' > packages/quiet/package.evolve
  {
    printf 'from Rattle.halves.specs use Back\nfrom Rattle.machine.specs use Machine, at\nfrom Rattle.terms.specs use Terms\nfrom RattleGenerated.Prelude use ℕ\n\n'
    printf 'abbrev pub quiet : Machine\nquiet = record { State = ℕ; first = 0; step = λ s event. (s, 0) }\n\nabbrev pub quiet_at : ℕ → Machine\nquiet_at s = at quiet s\n\n'
    printf 'pub quiet_backs : (m : Terms) → Back m quiet\nquiet_backs m s event = omega\n'
  } > packages/quiet/specs/Lib.antt
  {
    printf '#![targets("x86_64-linux")]\n\nuse machine::Machine;\n\n#[derive(Drop)]\nstruct Quiet {\n    kept: u64,\n}\n\n'
    printf 'impl<level l> Machine<l> for Quiet where l >= 1 {\n    ghost meaning = { λ it. specs.quiet_at it.kept };\n\n    #[total]\n    fn step(&mut self, _event: u64) -> u64 {\n        0\n    }\n}\n\n'
    printf '#[total]\npub fn quiet_open<level l>() -> impl Machine<l> + Drop<l>\nwhere\n    l >= 1,\n    logic l\n    ensures { result-Machine.meaning result ≡ specs.quiet }\n{\n    Quiet { kept: 0 }\n}\n'
  } > packages/quiet/src/lib.rt
  cp packages/plans/proofs/Lib.antt packages/quiet/proofs/
}
crowd() {
  local value
  mkdir -p packages/crowd/specs packages/crowd/proofs packages/crowd/src
  {
    printf '(package crowd\n  (use plans)\n  (mean Wide () (fn Nat Prop))\n  (mean spread () (fn Nat (fn Nat (fn Nat Nat))))\n'
    for value in {1..30}; do printf '  (know wide_%s () () ((Wide %s)))\n' "$value" "$value"; done
    printf '  (know spreads ((a Nat) (b Nat) (v Nat)) ((Wide a) (Wide b)) ((plans.Fits v (spread a b v))))\n'
    printf '  (impl spread_pass ((a Nat) (b Nat) (v Nat)) ((Wide a) (Wide b)) (spread a b v) Nat total))\n'
  } > packages/crowd/package.evolve
  {
    printf 'from Rattle.plans.specs use Fits\nfrom RattleGenerated.Prelude use ℕ, ◌≤◌\n\n'
    printf 'abbrev pub Wide : ℕ → Type 0\nWide n = n ≤ 99\n\nabbrev pub spread : ℕ → ℕ → ℕ → ℕ\nspread a b v = 3\n\n'
    for value in {1..30}; do printf 'pub wide_%s : Wide %s\nwide_%s = omega\n\n' "$value" "$value" "$value"; done
    printf 'pub spreads : (a : ℕ) → (b : ℕ) → (v : ℕ) → Wide a → Wide b → Fits v (spread a b v)\nspreads a b v one other = omega\n'
  } > packages/crowd/specs/Lib.antt
  {
    printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn spread_pass(a: &u64, b: &u64, v: &u64) -> u64\n'
    printf '    requires { specs.Wide a.now × specs.Wide b.now }\n    ensures { result ≡ specs.spread a.now b.now v.now }\n{\n    3\n}\n'
  } > packages/crowd/src/lib.rt
  cp packages/plans/proofs/Lib.antt packages/crowd/proofs/
}
twins() {
  cp -R packages/plans packages/plans_twin
  sed -i 's/plans/plans_twin/g' packages/plans_twin/package.evolve
}
overflows() {
  steady
  sed -i 's/(Even 6)/(Even 12)/' packages/limits_more/package.evolve
  sed -i 's/≡ 6/≡ 12/; s/Even 6/Even 12/' packages/limits_more/specs/Lib.antt
}
rewrites() { printf '(problem\n  (inputs (view Nat))\n  (yield view Nat))\n' > contract/plan; }
bumps() { git -C tools/evolve commit -q --allow-empty -m moved; }
selects() { printf '(log (bind choice (plans.plan %s %s view)))\n' "$2" "$3" > "contract/$1.log"; }
if [ "$part" = raced ]; then
  printf 'friend\n' > "$trial/author"
  before="$(git -C "$trial/origin.git" rev-parse main)"
  propose equal selects plan 4 '3 '
  propose limited selects plan 2 1
  propose answers selects plan 2 8
  propose advised selects advised 2 3
  propose priced sed -i 's/100/1/' contract/cost
  propose cheaper selects plan 2 3
  propose beside idle
  expect equal false 0 'not better'
  expect limited false 0 'the new selection crosses a limit'
  expect answers false 0 'answer differently'
  expect advised false 0 'only advises'
  expect priced false 0 'contract/cost is changed, not added'
  [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without a race that was won\n'; failed=1; }
  expect cheaper false 0 'admitted as'
  expect beside false 0 'admitted as'
  rm -rf "$trial"
  exit "$failed"
fi
if [ "$part" = hosted ]; then
  printf 'friend\n' > "$trial/author"
  before="$(git -C "$trial/origin.git" rev-parse main)"
  propose twinned twins
  propose idled idle
  propose false overflows
  propose rewritten rewrites
  propose served steady
  propose crowded crowd
  propose parted part
  propose shown shows_use mirror kept_pass
  propose misshown shows_use likewise nothing
  propose bumped bumps
  expect twinned false 0 'plans_twin is plans under other names'
  expect false false 0 'refused'
  expect rewritten false 0 'contract/plan is changed, not added'
  expect bumped false 0 'tools/evolve is changed, not added'
  expect shown true 0 '(mirror serves packages/mirror/case/problem)'
  withdraw draft 'is a draft, so nothing is merged'
  withdraw late 'is a draft, so nothing is merged'
  withdraw closed 'is closed, so nothing is merged'
  grep -q '(realize served_1' "$trial/shown.log" || { printf 'DIFFERS  the case of a package is not realized\n'; failed=1; }
  expect misshown true 0 '(the case of likewise does not hold: (refused 1 (no-such-impl likewise.nothing)))'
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
  expect crowded false 0 'admitted as'
  unset EVOLVE_CERTIFIER
  git checkout -q main
  git submodule --quiet update --force
  git pull -q "$trial/origin.git" main
  propose meanwhile early
  expect idled false 0 'admitted as' main "$(git -C "$trial/origin.git" rev-parse meanwhile)"
  ! grep -q 'decided again' "$trial/idled.log" || { printf 'DIFFERS  a package was verified again though only another one was added\n'; failed=1; }
  git -C "$trial/origin.git" cat-file -e main:packages/early/package.evolve || { printf 'DIFFERS  what was merged meanwhile is lost\n'; failed=1; }
  git checkout -q main
  git pull -q "$trial/origin.git" main
  propose rewritten_meanwhile unrelated
  grep -q 'no candidate that needs idle was found' "$trial/idled.log" || { printf 'DIFFERS  a package without a candidate is not remarked on\n'; failed=1; }
  expect served false 0 'admitted as' main "$(git -C "$trial/origin.git" rev-parse rewritten_meanwhile)"
  ! grep -q 'decided again' "$trial/served.log" || { printf 'DIFFERS  a package was verified again though nothing that it rests on changed\n'; failed=1; }
  git checkout -q main
  git pull -q "$trial/origin.git" main
  propose related_meanwhile related
  propose opened_meanwhile opens_to_all
  expect parted false 0 'admitted as' main "$(git -C "$trial/origin.git" rev-parse opened_meanwhile)"
  tools/evolve/evolve stands main related_meanwhile parted quiet > "$trial/related" && { printf 'DIFFERS  a change to a package that is used goes unnoticed\n'; failed=1; }
  grep -q 'packages/halves/specs/Lib.antt changed' "$trial/related" || { printf 'DIFFERS  a change to a package that is used is not named\n'; failed=1; }
  grep -q 'decided again' "$trial/parted.log" || { printf 'DIFFERS  a package was merged beside a host that it was not verified with\n'; failed=1; }
  grep -q '(quiet serves contract/whole)' "$trial/parted.log" || { printf 'DIFFERS  a part does not serve the contract of the whole\n'; failed=1; }
  git -C "$trial/origin.git" cat-file -e main:packages/steady/package.evolve || { printf 'DIFFERS  the admitted package is not on main\n'; failed=1; }
  rm -rf "$trial"
  exit "$failed"
fi
faster_finder() { cp "$root/framework/scenarios/self/in_place.log" evolve.config; }
default_finder() { printf '(log)\n' > evolve.config; }
if [ "$part" = configured ]; then
  propose tuned faster_finder
  chance tuned false 0 'admitted as'
  said="$(cat "$trial/message")"
  form='^Admit evolve\.config \(#7\)
Verified against [0-9a-f]{40} by the admission workflow\.

\(heat \(draw [0-9]+\) \(old [0-9]+\) \(new [0-9]+\)\)
\(heat \(draw [0-9]+\) \(old [0-9]+\) \(new [0-9]+\)\)$'
  [[ "$said" =~ $form ]] || { printf 'DIFFERS  the merge of a configuration says:\n%s\n' "$said"; failed=1; }
  git checkout -q main
  git pull -q "$trial/origin.git" main
  before="$(git -C "$trial/origin.git" rev-parse main)"
  propose untuned default_finder
  expect untuned false 0 'not better'
  [ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  a configuration that is not better is on main\n'; failed=1; }
  rm -rf "$trial"
  exit "$failed"
fi
if [ "$part" = measured ]; then
  propose copied copies
  propose gained gains
  propose again copies_again
  propose folded folds
  propose renamed renames
  expect copied false 0 '(not better)'
  chance gained false 0 'admitted as'
  expect folded false 0 'fold_copy brings no case'
  expect again false 0 '(not better)'
  expect renamed false 0 'finder_twin is finder_in_place under other names'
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
propose case_opens opens
propose case_known opened
propose split splits
propose mixed mixes
propose in_pieces pieced
propose with_padding padded
propose about_itself selfish
propose crowded crowds
propose rivalled rivals
propose smuggled carried
propose by_case cased
propose by_case_and_split cased_and_split
propose idling idles
propose commented comments
propose repeated repeats
propose false lies
propose unclaimed silent
propose helped helps
propose strayed strays
propose hushed hushes
propose loosened loosens
propose shadowed shadows
propose added adds

git checkout -q -b rested main
rested="$(./evolve rests)"
printf 'page\n' >> README.md
printf 'page\n' > library/text/PAGE.md
git add -A
git commit -q -m page
[ "$(./evolve rests)" = "$rested" ] || { printf 'DIFFERS  a page changes what the proofs rest on\n'; failed=1; }
printf '\n' >> library/text/package.evolve
git commit -q -am change
[ "$(./evolve rests main)" != "$rested" ] || { printf 'DIFFERS  a changed package waits\n'; failed=1; }
git checkout -q added
[ "$(./evolve rests)" != "$rested" ] || { printf 'DIFFERS  a new package does not change what the proofs rest on\n'; failed=1; }
[ "$(./evolve rests added~1)" = "$rested" ] || { printf 'DIFFERS  a new package does not wait\n'; failed=1; }
git checkout -q main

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
expect commented false 0 'has a comment'
expect repeated false 0 'twice_twice known'
expect false false 0 'refused'
expect unclaimed false 0 'trial_adds brings no case'
expect helped false 0 'refused'
expect strayed false 0 'payload.rt is outside a library package'
expect hushed false 0 'hushed rests on untold, of which nothing is said'
expect loosened false 0 'refused'
expect shadowed false 0 'the package name evolve is reserved'
expect in_pieces true 0 'publication is paused'
expect with_padding false 0 'nothing shows what padding is good for'
expect about_itself false 0 'nothing shows what'
expect crowded false 0 'under other names'
expect rivalled false 0 'the case can be built without'
expect by_case true 0 'once is needed by the case of whole'
expect by_case_and_split true 0 'once is needed by the case of whole'
expect idling false 0 'nothing shows what nop is good for'
expect smuggled false 0 'nothing shows what words is good for'
expect added true 0 'publication is paused'
withdraw late 'is a draft, so nothing is merged'
expect added false 0 'no longer targets main' elsewhere
[ "$(git -C "$trial/origin.git" rev-parse main)" = "$before" ] || { printf 'DIFFERS  main moved without an admission\n'; failed=1; }
moved="$(git -C "$trial/origin.git" rev-parse repeated)"
expect added false 0 'admitted as' main "$moved"
grep -qxF "refs/heads/added $(git -C "$trial/origin.git" rev-parse added)" "$trial/cleared" || { printf 'DIFFERS  the branch that was merged stays\n'; failed=1; }
expect restructured false 0 'so they never ran'
grep -qxF "refs/heads/restructured $(git -C "$trial/origin.git" rev-parse restructured)" "$trial/cleared" || { printf 'DIFFERS  the branch that was brought up to date and merged stays\n'; failed=1; }
expect case_known false 0 'can be built without folder'
touch "$trial/stacked"
expect split false 0 'The branch `split` stays, since another open pull request may need it'
rm "$trial/stacked"
printf 'fork/trial\n' > "$trial/source"
expect case_opens false 0 'admitted as'
rm "$trial/source"
if grep -E 'refs/heads/(split|case_opens|main|elsewhere|idling|false) ' "$trial/cleared"; then printf 'DIFFERS  a branch is gone that should stay\n'; failed=1; fi
git -C "$trial/origin.git" cat-file -e main:library/trial_adds/package.evolve || { printf 'DIFFERS  the admitted package is not on main\n'; failed=1; }
[ "$(git -C "$trial/origin.git" rev-parse main~4)" = "$moved" ] || { printf 'DIFFERS  the admission does not sit on the base that moved under it\n'; failed=1; }
rm -rf "$trial"
exit "$failed"
