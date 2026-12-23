#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$root"
failed=0

refuse() {
  printf 'lint: %s\n' "$1"
  failed=1
}

if [ "$#" -eq 1 ]; then
  [ -d "$1" ] || exit 0
  while IFS= read -r file; do
    ! grep -nE '(^|[^a-z])(axiom|unproved|\?[a-z])' "$file" | sed -n 1,3p | grep . || refuse "$file leaves something unproved"
  done < <(find "$1" -type f -name '*.antt' | LC_ALL=C sort)
  exit "$failed"
fi

ours() {
  find framework library -path framework/filter -prune -o -type f "$@" -print | LC_ALL=C sort
}

while IFS= read -r file; do
  ! grep -nE '(^|[[:space:]])//' "$file" | sed -n 1,3p | grep . || refuse "$file has a comment"
done < <(ours -name '*.rt')
while IFS= read -r file; do
  ! grep -nE '(^|[[:space:]])--([[:space:]]|$)' "$file" | sed -n 1,3p | grep . || refuse "$file has a comment"
  ! grep -nE '(^|[^a-z])(axiom|unproved|\?[a-z])' "$file" | sed -n 1,3p | grep . || refuse "$file leaves something unproved"
done < <(ours -name '*.antt')
while IFS= read -r file; do
  ! sed 1d "$file" | grep -nE '^[[:space:]]*#([^!]|$)' | sed -n 1,3p | grep . || refuse "$file has a comment"
  bash -n "$file" || refuse "$file does not parse"
done < <(ours -name '*.sh'; printf 'evolve\n')
while IFS= read -r file; do
  case "$file" in
    *.rt | *.antt | *.sh | *.evolve | *.ask | *.log | *.reply | *.input | *.session | */problem | */case/log | framework/admission/settings | framework/admission/host.yml | framework/admission/start.yml | framework/scenarios/packages | framework/race/library) ;;
    *) refuse "$file is of no known kind" ;;
  esac
done < <(ours)
while IFS= read -r file; do
  ! grep -nP '\t| +$' "$file" | sed -n 1,3p | grep . || refuse "$file has a tab or a trailing space"
done < <(ours -name '*.rt'; ours -name '*.antt'; ours -name '*.evolve')
while IFS= read -r package; do
  name="$(basename "$package")"
  head -n 1 "$package/package.evolve" 2> /dev/null | grep -qx "(package $name" || refuse "$package does not declare itself"
  if grep -rlE "\b($name::|Rattle\.$name\.|${name}_bound)|b?\"$name\"" framework --exclude-dir=scenarios --include='*.rt' --include='*.sh' --include='*.antt' evolve \
    | grep -v '^framework/admission/trial.sh$' | grep .; then
    refuse "the framework names the package $name"
  fi
done < <(find library -mindepth 1 -maxdepth 1 -type d | LC_ALL=C sort)
exit "$failed"
