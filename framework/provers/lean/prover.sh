#!/usr/bin/env bash

package_file='(package\.evolve|Lib\.lean)'
prover_builds=""
prover_unpacks=1
prover_is_shared=1
export EVOLVE_LEAN_DIR="${EVOLVE_LEAN_DIR:-$HOME/.local/share/evolve/lean}"
prover_settings=(EVOLVE_LEAN_DIR)
prover_packages=()
lean_out="$work/$toolchain_out"
source "$root/framework/provers/lean/rules.sh"
prover_reads_beside="$lake_place"

proved_here() {
  grep -lxF '  (in lean)' -- "$@" || true
}

proofs_of() {
  printf '%s\n' "$1"
}

prover_fetch() {
  local dest="$1" scratch version sum="$lean_archive_sha" from="${EVOLVE_LEAN_ARCHIVE:-}"
  local -a modules=()
  [ ! -e "$dest" ] || fail "$dest already exists"
  version="$(lean_wanted)"
  [[ "$version" =~ ^4\.[0-9]+\.[0-9]+(-rc[0-9]+)?$ ]] || fail "not a release of Lean 4: $version"
  [ "$version" = "$lean_version" ] || sum="$(curl -fsSL --proto =https --retry 5 "https://api.github.com/repos/leanprover/lean4/releases/tags/v$version" \
    | jq -er --arg name "lean-$version-linux.tar.zst" '.assets[] | select(.name == $name) | .digest | ltrimstr("sha256:")')" || fail "there is no Lean $version to fetch"
  mkdir -p "$(dirname "$dest")"
  scratch="$(mktemp -d "$(dirname "$dest")/evolve-lean.XXXXXX")"
  from="${from:-https://github.com/leanprover/lean4/releases/download/v$version/lean-$version-linux.tar.zst}"
  if [ -f "$from" ]; then
    ln -s "$(realpath "$from")" "$scratch/archive"
  else
    curl -fsSL --proto =https --retry 5 -o "$scratch/archive" "$from" || { rm -rf "$scratch"; fail "Lean could not be fetched from $from"; }
  fi
  printf '%s  %s\n' "$sum" "$scratch/archive" | sha256sum -c --quiet || { rm -rf "$scratch"; fail "what arrived is not Lean $version"; }
  mkdir "$scratch/lean"
  tar --zstd --no-same-owner --strip-components=1 -xf "$scratch/archive" -C "$scratch/lean"
  printf '%s\n' "$sum" > "$scratch/lean/evolve.pin"
  mv "$scratch/lean" "$dest"
  rm -rf "$scratch"
  [ -n "$lake_place" ] || return 0
  mapfile -t modules < <(cat "$repository/$shelf"/*/Lib.lean 2> /dev/null | sed -nE 's/^(public )?import ([A-Za-z0-9_.]+)$/\2/p' | grep -v '^Evolve\.' | LC_ALL=C sort -u)
  (
    cd "$lake_place"
    export PATH="$dest/bin:$PATH"
    ! grep -q '"name": *"mathlib"' lake-manifest.json || lake exe cache get
    mapfile -t -O "${#modules[@]}" modules < <(host_says base)
    [ "${#modules[@]}" -eq 0 ] || lake build "${modules[@]/#/+}"
  ) >&2 || fail "what $lake_place depends on could not be built"
  lake_paths "$dest/bin/lake" > "$dest/evolve.paths"
}

in_order() {
  local name used
  local -A seen=()
  ordered=()
  for name in "$@"; do
    closure_of "$name"
    [ "${closure[-1]}" = "$name" ] || fail "what $name rests on is not known"
    for used in "${closure[@]}"; do
      [ -z "${seen[$used]:-}" ] || continue
      seen[$used]=1
      ordered+=("$used")
    done
  done
}

is_known() {
  local placed
  local -a closure=()
  closure_of "$1"
  place_package "$1"
  is_attested "$1" "$placed" "${closure[@]:0:${#closure[@]}-1}"
}

learn_proved() {
  [ -z "$lake_place" ] || recall_base
  learn_grounds
  order_of "$@" > "$home/order.$BASHPID"
  learn_attested < "$home/order.$BASHPID"
  rm -f "$home/order.$BASHPID"
}

lacks_proof() {
  local name="$1" placed
  [ -z "$lake_place" ] || recall_base
  why="$base_lacks"
  [ -z "$why" ] || return 0
  learn_grounds
  place_package "$name"
  [ -f "$placed/Lib.lean" ] || { why="it has no Lib.lean"; return 0; }
  [ -f "$lean_out/$name/$name.theorem" ] || { why="it has no proof here yet"; return 0; }
  is_known "$name" || why="its files, or something that it rests on, changed after they were proved here"
}

order_of() {
  local name placed
  local -a closure=()
  for name in "$@"; do
    closure_of "$name"
    place_package "$name"
    printf '%s\t%s\t%s\n' "$name" "$placed" "${closure[*]:0:${#closure[@]}-1}"
  done
}

unsettled() {
  wait "$2" || true
  [ "$1" -ne "$undecided" ] || exit "$undecided"
  exit 1
}

ruled() {
  bash "$root/framework/provers/lean/rules.sh" "$1" "$host" "$home" "$lean_out"
}

told() {
  local line
  while IFS= read -r line; do
    [ -n "$(host_limit)" ] || continue
    printf '%s\n' "$line"
    [[ "$line" != *'"refused":"limit"'* ]] \
      || printf '(advice: prove a general lemma of your own first, often by induction on the size, and use it here. Otherwise cut this one into lemmas. The limit stays)\n'
  done
}

settle_packages() {
  local name
  local -a ordered=()
  learn_closures "$@"
  in_order "$@"
  learn_closures "${ordered[@]}"
  screen_together "${ordered[@]}"
  for name in "${ordered[@]}"; do [ -n "${proved[$name]:-}" ] || screen_package "$name"; done
  order_of "${ordered[@]}" | ruled settle > >(told) || unsettled "$?" "$!"
  base_recalled=""
  lean_stamps=()
  lean_grounds=""
  learn_proved "${ordered[@]}"
  for name in "${ordered[@]}"; do
    lacks_proof "$name"
    [ -z "$why" ] || fail "no proof of $name is at hand, so nothing is claimed about it: $why"
  done
  for name in "$@"; do proved[$name]=1; done
}

lend_here() {
  [ ! -e "$1" ] || fail "$1 already exists"
  exec bash "$root/framework/provers/lean/rules.sh" lend "$host" "$home" "$lean_out" "$@"
}

prove_ahead() {
  settle_packages "$@"
}

judge_together() {
  :
}

verify_package() {
  [ -n "${proved[$1]:-}" ] || settle_packages "$1"
}

declare_package() {
  local name="$1" dir
  local -a uses=() ordered=()
  dir="$(package_dir "$name")"
  [ -f "$dir/Lib.lean" ] || fail "the package $name has no Lib.lean"
  mapfile -t uses < <(sed -nE 's/^(public )?import Evolve\.([a-z][a-z0-9_]*)$/\2/p' "$dir/Lib.lean")
  if [ "${#uses[@]}" -gt 0 ]; then
    settle_packages "${uses[@]}"
    in_order "${uses[@]}"
  fi
  { [ "${#ordered[@]}" -eq 0 ] || order_of "${ordered[@]}"; printf '%s\t%s\t%s\n' "$name" "$dir" "${ordered[*]}"; } | ruled declare > >(told) || unsettled "$?" "$!"
  wrote cp "$home/lean_said" "$dir/package.evolve"
  printf '(wrote %s)\n' "$dir/package.evolve"
}

realize() {
  fail "a program is realized from packages that Rattle proves. Those that Lean proves hold definitions and facts"
}

rebuild() {
  realize
}
