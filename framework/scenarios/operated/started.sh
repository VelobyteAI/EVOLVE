here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
source="$(dirname "$EVOLVE")"
export EVOLVE_HOME="${EVOLVE_HOME:-$source/.evolve}"
export GIT_CONFIG_GLOBAL="$OUT/started.git" GIT_CONFIG_SYSTEM=/dev/null
export GIT_AUTHOR_NAME=trial GIT_AUTHOR_EMAIL=trial@example.invalid GIT_COMMITTER_NAME=trial GIT_COMMITTER_EMAIL=trial@example.invalid
rm -rf "$OUT/started" "$OUT/seed" "$GIT_CONFIG_GLOBAL"
mkdir "$OUT/seed" "$OUT/started"
cp -R "$source/evolve" "$source/evolve.config" "$source/framework" "$source/library" "$OUT/seed/"
git -C "$OUT/seed" init -q
git -C "$OUT/seed" add -A
git -C "$OUT/seed" commit -q -m seed
git -C "$OUT/seed" tag library-20260101.9
git -C "$OUT/seed" tag library-20260101.10
git -C "$OUT/seed" commit -q --allow-empty -m later
git config --global protocol.file.allow always
git config --global "url.$OUT/seed.insteadOf" https://github.com/VelobyteAI/EVOLVE
git -C "$OUT/started" init -q
git -C "$OUT/started" remote add origin https://github.com/someone/new.git
sed -n '/^```sh$/,/^```$/p' "$here/../../../docs/start.md" | grep -v -e '^```' -e 'evolve toolchain' > "$OUT/started.steps"
(cd "$OUT/started" && bash -euo pipefail "$OUT/started.steps") > "$OUT/started.said" 2>&1 || { printf 'the page stopped:\n'; tail -n 20 "$OUT/started.said"; }
grep -xE '\(wrote .*\)|\(verified .*\)|\(stands .*\)' "$OUT/started.said" | sed -E 's/[0-9a-f]{40}/COMMIT/'
(cd "$OUT/started" && git -C evolve checkout -q "$(git -C "$OUT/seed" rev-parse HEAD)" && evolve/evolve init library contract/plan | grep '^(stands'; git -C evolve checkout -q library-20260101.10) || true
grep -o 'rewrite first_join.twice_joins 0 forth' "$OUT/started.said" | head -n 1
tail -n 1 "$OUT/started.said"
printf '\n'
cat "$OUT/started/evolve.host" "$OUT/started/library/SHARE"
grep -A 1 '^By committing' "$OUT/started.said"
(cd "$OUT/started" && rm library/SHARE && evolve/evolve init library contract/plan | tail -n 1; rm .github/workflows/graphide.yml; evolve/evolve init library contract/plan > /dev/null; ls library/SHARE .github/workflows/graphide.yml 2>&1; evolve/evolve graphide | sed -E 's/[0-9a-f]{40}/COMMIT/') || true
(cd "$OUT/started" && evolve/evolve init library contract/none 2>&1; rm evolve.host; evolve/evolve init library contract/none 2>&1; ls evolve.host 2>&1) | grep -E '^evolve:|^ls:' | sed "s|$OUT|OUT|g"
(cd "$OUT/started" && rm -f evolve.host library/SHARE .github/workflows/graphide.yml && evolve/evolve init library --prover lean > /dev/null 2>&1; cat evolve.host; ls library/SHARE .github/workflows/graphide.yml 2>&1) || true
(
  cd "$OUT/started"
  rm -f evolve.host library/SHARE .github/workflows/graphide.yml
  evolve/evolve init library contract/plan > /dev/null
  rm library/SHARE
  mkdir -p more/contract more/library
  cp contract/plan more/contract/plan
  evolve/evolve init library/ contract/plan more/contract/plan | grep '^(added'
  evolve/evolve init library more/contract/plan | grep '^(added' || true
  evolve/evolve init more/library more/contract/plan 2>&1 || true
  evolve/evolve init library --prover lean 2>&1 || true
  cp contract/plan "more/contract/a plan"
  evolve/evolve init library "more/contract/a plan" 2>&1 | tail -n 1
  evolve/evolve graphide > /dev/null
  sed -i '/^  pull_request:/d' .github/workflows/graphide.yml
  sed -i -e 's/runner: graphide/runner: mine/' .github/workflows/evolve.yml
  evolve/evolve init library | grep 'form' || true
  grep -c 'pull_request:' .github/workflows/graphide.yml
  sed -i 's/^    if: .*/    if: true/' .github/workflows/evolve.yml
  evolve/evolve init library | grep 'form' || true
  grep 'runner: ' .github/workflows/evolve.yml
  grep -c 'evolve/AGENTS.md' AGENTS.md
  rm AGENTS.md
  printf 'Ours.\n' > CLAUDE.md
  evolve/evolve init library | grep '^(added to'
  evolve/evolve init library | grep '^(added to' || true
  sed -n '1,3p' CLAUDE.md
  ls AGENTS.md 2>&1 || true
  cat evolve.host
  ls library/SHARE evolve.host.next 2>&1 || true
  printf 'library library\ncontract contract/plan\n' > more/evolve.host
  EVOLVE_HOST="$PWD/more" evolve/evolve host library 2>&1
) | sed "s|$OUT|OUT|g"
(
  cd "$OUT/started"
  mkdir bin
  cat > bin/gh <<'EOF'
#!/usr/bin/env bash
case "$*" in
  *PATCH*) [ -e may ] || exit 1; printf 'true\n' > goes; cat goes ;;
  *delete_branch_on_merge) cat goes ;;
  *) exit 1 ;;
esac
EOF
  chmod +x bin/gh
  export PATH="$PWD/bin:$PATH"
  told() { evolve/evolve init library contract/plan | grep -o 'automatically delete head branches\|This was turned on for you' || printf 'nothing said\n'; }
  printf 'false\n' > goes
  rm evolve.host && told
  touch may
  rm evolve.host && told
  told
  printf 'false\n' > goes
  told
  cat goes
)
rm -rf "$OUT/started" "$OUT/seed" "$OUT/started.git" "$OUT/started.steps" "$OUT/started.said"
