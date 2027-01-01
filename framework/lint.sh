#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$root"
failed=0

refuse() {
  printf 'lint: %s\n' "$1"
  failed=1
}

refuse_where() {
  local pattern="$1" why="$2" file found status=0
  shift 2
  found="$("$@" | tr '\n' '\0' | xargs -0 -r grep -lE -- "$pattern")" || status=$?
  [ "$status" -eq 0 ] || [ "$status" -eq 123 ] || refuse "the sources could not be searched"
  [ -n "$found" ] || return 0
  while IFS= read -r file; do
    grep -nE "$pattern" "$file" | sed -n 1,3p
    refuse "$file $why"
  done <<< "$found"
}

unproved='(^|[^a-z])(axiom|unproved|\?[a-z])'
if [ "$#" -eq 1 ]; then
  [ -d "$1" ] || exit 0
  proofs_there() { find "$place" -type f -name '*.antt' | LC_ALL=C sort; }
  place="$1"
  refuse_where "$unproved" 'leaves something unproved' proofs_there
  exit "$failed"
fi

ours() {
  find framework library -path framework/filter -prune -o -type f "$@" -print | LC_ALL=C sort
}

refuse_where '(^|[[:space:]])//' 'has a comment' ours -name '*.rt'
refuse_where '(^|[[:space:]])--([[:space:]]|$)' 'has a comment' ours -name '*.antt'
refuse_where "$unproved" 'leaves something unproved' ours -name '*.antt'
while IFS= read -r file; do
  ! sed 1d "$file" | grep -nE '^[[:space:]]*#([^!]|$)' | sed -n 1,3p | grep . || refuse "$file has a comment"
  bash -n "$file" || refuse "$file does not parse"
done < <(ours -name '*.sh'; printf 'evolve\n')
while IFS= read -r file; do
  case "$file" in
    *.rt | *.antt | *.sh | *.evolve | *.ask | *.log | *.reply | *.input | *.session | framework/provers/*/*.lean | framework/provers/*/*.c | */reply | framework/provers/*/trial/forged/*/*.text | framework/provers/*/trial/lake/* | */problem | */case/log | framework/admission/settings | framework/admission/agents | framework/admission/*.yml | framework/scenarios/packages | framework/race/library | library/SHARE) ;;
    *) refuse "$file is of no known kind" ;;
  esac
done < <(ours)
refuse_where $'\t| +$' 'has a tab or a trailing space' ours \( -name '*.rt' -o -name '*.antt' -o -name '*.evolve' \)
while IFS= read -r package; do
  name="$(basename "$package")"
  head -n 1 "$package/package.evolve" 2> /dev/null | grep -qx "(package $name" || refuse "$package does not declare itself"
  if grep -rlE "(^|[^A-Za-z0-9_:])(::)?$name::|\b(Rattle\.$name\.|${name}_bound)|b?\"$name\"" framework --exclude-dir=scenarios --include='*.rt' --include='*.sh' --include='*.antt' evolve \
    | grep -v '^framework/admission/trial.sh$' | grep .; then
    refuse "the framework names the package $name"
  fi
done < <(find library -mindepth 1 -maxdepth 1 -type d | LC_ALL=C sort)
exit "$failed"
