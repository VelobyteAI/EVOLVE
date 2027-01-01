#!/usr/bin/env bash

prover_builds=1
judged_at_once=24
prover_is_shared=1
prover_settings=()
prover_packages=(evolve untold)
witness_stands=""
package_file='(package\.evolve|src/[A-Za-z0-9_/]+\.rt|case/(problem|log)|(specs|proofs|lemmas)/[A-Za-z0-9_/]+\.antt)'

proved_here() {
  grep -LE '^  \(in [a-z]+\)$' -- "$@" || true
}

proofs_of() {
  printf '%s\n%s_bound\n' "$1" "$1"
}

bounded() {
  local package used
  for package in "$@"; do
    closure_of "$package"
    for used in "${closure[@]}"; do
      [[ "$used" != evolve && ! "$used" =~ ^call[1-9][0-9]*$ ]] || return 1
    done
  done
}

bound_effects() {
  local dir="$1"
  shift
  bounded "$@" || return 0
  install -D -m 0644 "$root/framework/bounds/Allows.antt" "$dir/specs/Allows.antt"
  if [ ! -f "$dir/specs/Lib.antt" ]; then
    printf 'pub mod Allows\n' > "$dir/specs/Lib.antt"
  elif [[ "$(head -n 1 "$dir/specs/Lib.antt")" == mod\ * ]]; then
    sed -i '1a pub mod Allows' "$dir/specs/Lib.antt"
  else
    sed -i '1i pub mod Allows\n' "$dir/specs/Lib.antt"
  fi
}

stage_package() {
  local name="$1" dir staged part
  dir="$(package_dir "$name")"
  if [ -f "$dir/src/lib.rt" ] && { [ -f "$dir/specs/Allows.antt" ] || ! bounded "$name"; }; then
    printf '%s\n' "$dir"
    return 0
  fi
  staged="$home/staged/$name"
  rm -rf "$staged"
  mkdir -p "$staged"
  for part in src specs proofs lemmas; do
    [ ! -d "$dir/$part" ] || cp -RL "$dir/$part" "$staged/$part"
  done
  if [ ! -f "$staged/src/lib.rt" ]; then
    mkdir -p "$staged/src"
    printf '#![targets("x86_64-linux")]\n' > "$staged/src/lib.rt"
  fi
  [ -f "$staged/specs/Allows.antt" ] || bound_effects "$staged" "$name"
  printf '%s\n' "$staged"
}

attest() {
  local name="$1" source="$2"
  shift
  has_out "$name" \
    && [ "$(stamp_at "$name")" = "$(grounds_of "$@" | digest)" ] \
    || fail "no proof of the crate $name from $source is at hand, so nothing is claimed about it"
}

package_crate() {
  local name="$1" used
  [ -z "${packaged[$name]:-}" ] || return 0
  ! is_settled "$name" || { packaged[$name]=1; return 0; }
  closure_of "$name"
  local -a below=("${closure[@]:0:${#closure[@]}-1}")
  for used in "${below[@]}"; do
    package_crate "$used"
  done
  crate lib "$name" "$(stage_package "$name")" "${below[@]}"
  packaged[$name]=1
}

modules_declared() {
  local file module
  while IFS= read -r file; do
    module="$(basename "$file" .rt)"
    grep -rqsE --include='*.rt' "^(pub )?mod $module;" "$2" || fail "$1: src/$file is not a module of the package"
  done < <(cd "$2" && find -L . -type f ! -path ./lib.rt -printf '%P\n')
}

bound_below() {
  local used
  closure_of "$1"
  below=("${closure[@]}")
  if grep -q '^  (recast ' "$(package_dir "$1")/package.evolve"; then
    for used in "${closure[@]:0:${#closure[@]}-1}"; do
      below+=("${used}_bound")
    done
  fi
}

renew_few() {
  local used
  local -a stale=() all=()
  all_under "$@"
  for used in "${all[@]}"; do is_own "$used" || stale+=("$used"); done
  [ "${#stale[@]}" -le 3 ] || return 0
  for used in "${stale[@]}"; do
    screen_package "$used"
    package_crate "$used"
    mark_own "$used"
  done
}

lay_out() {
  local name used
  learn_closures "$@"
  renew_few "$@"
  for name in "$@"; do
    [ -z "${proved[$name]:-}" ] || continue
    ! is_settled "$name" || { proved[$name]=1; continue; }
    closure_of "$name"
    for used in "${closure[@]}"; do
      [ -z "${needs[$used]+known}" ] || continue
      jobs+=("$used" "${used}_bound")
      needs[$used]=""
    done
  done
  learn_closures "${!needs[@]}"
  learn_texts "${!needs[@]}"
  learn_files "${!needs[@]}"
  for name in "${!needs[@]}"; do
    package_dir "$name" > /dev/null
    closure_of "$name"
    needs[$name]="${closure[*]:0:${#closure[@]}-1}"
    bound_below "$name"
    needs[${name}_bound]="${below[*]}"
  done
}

do_ahead() {
  local job="$1" used
  for used in ${needs[$job]}; do
    if [[ "$used" = *_bound ]]; then proved[${used%_bound}]=1; else packaged[$used]=1; fi
  done
  if [[ "$job" = *_bound ]]; then prove_package "${job%_bound}"; else screen_package "$job"; package_crate "$job"; fi
}

prove_ahead() {
  local lanes job used ready pid failed="" running=0
  local -a jobs=() below=()
  local -A needs=() begun=() ended=() doing=()
  lay_out "$@"
  lanes=$((toolchain_threads / 4 < 4 ? toolchain_threads / 4 : 4))
  [ "$lanes" -gt 1 ] || return 0
  while :; do
    for job in "${jobs[@]}"; do
      [ -z "$failed" ] && [ "$running" -lt "$lanes" ] || break
      [ -z "${begun[$job]:-}" ] || continue
      ready=1
      for used in ${needs[$job]}; do [ -n "${ended[$used]:-}" ] || { ready=""; break; }; done
      [ -n "$ready" ] || continue
      (toolchain_threads=$((toolchain_threads / 2)); do_ahead "$job") > /dev/null 2>&1 &
      doing[$!]="$job" begun[$job]=1 running=$((running + 1))
    done
    [ "$running" -gt 0 ] || break
    if wait -n -p pid; then
      job="${doing[$pid]}"
      ended[$job]=1
      if [[ "$job" = *_bound ]]; then proved[${job%_bound}]=1; else packaged[$job]=1; fi
    else
      failed=1
    fi
    running=$((running - 1))
  done
}

is_caller() {
  [[ "$1" =~ ^(call[1-9][0-9]*|exact_copy)$ ]]
}

note_bound() {
  printf '%s\n' "$2" > "$home/bound/$1_bound.key"
  mark_settled "$1"
}

seek_bound() {
  local name="$1" bound="$home/bound/$1_bound" place part answers said grounds known
  local -a below=()
  bound_below "$name"
  for part in "${below[@]}"; do
    [[ "$part" == *_bound ]] && is_caller "${part%_bound}" || continue
    seek_bound "${part%_bound}"
    [ -z "$why" ] || return 0
  done
  answers_rest_on "$name"
  place="$bound"
  if [ ! -d "$bound" ] || ! is_answered "$name" "$answers"; then
    place="$home/asked/${name}_bound"
    said="$(write_bound "$name" "$place" 2>&1)" || { why="${said#evolve: }"; return 0; }
    disclosed_before "$place/proofs/Lib.antt"
  fi
  seek_proof "${name}_bound" "$place" "${below[@]}"
  if [ -n "$why" ]; then
    why="what it declares is not proved here: $why"
    rm -rf "$home/asked"
    return 0
  fi
  if [ "$place" != "$bound" ]; then
    rm -rf "$bound" "$bound.key"
    mkdir -p "$home/bound"
    mv -T "$place" "$bound"
    toolchain_place "$work" "${name}_bound" "$bound"
  fi
  note_bound "$name" "$answers"
}

seek_verdict() {
  local name="$1" grounds
  local -a below=()
  if [ -z "$witness_stands" ]; then
    witness_stands=no
    seek_proof cli "$root/framework/filter"
    [ -n "$why" ] || seek_proof witness "$root/framework/witness" cli
    [ -n "$why" ] || witness_stands=yes
  fi
  why=""
  bound_below "$name"
  [ "$witness_stands" = yes ] && has_verdict "$name" "${below[@]}" "${name}_bound" cli witness || why="Rattle has given no verdict on it here"
}

lacks_proof() {
  local name="$1" said grounds
  why=""
  if is_caller "$name" || ! is_settled "$name"; then
    said="$(screen_package "$name" 2>&1)" || { why="${said#evolve: }"; return 0; }
    closure_of "$name"
    seek_proof "$name" "$(stage_package "$name")" "${closure[@]:0:${#closure[@]}-1}"
    [ -z "$why" ] && ! is_caller "$name" || return 0
    seek_bound "$name"
    [ -z "$why" ] || return 0
  fi
  seek_verdict "$name"
}

prove_package() {
  local name="$1" bound part answers
  [ -z "${proved[$name]:-}" ] || return 0
  if is_settled "$name"; then
    proved[$name]=1
    return 0
  fi
  screen_package "$name"
  package_crate "$name"
  local -a below=()
  bound_below "$name"
  local -a crates=("${below[@]}")
  for part in "${crates[@]}"; do
    [[ "$part" != *_bound ]] || prove_package "${part%_bound}"
  done
  bound="$home/bound/${name}_bound"
  answers_rest_on "$name"
  if [ ! -d "$bound" ] || ! is_answered "$name" "$answers"; then
    write_bound "$name" "$bound"
  fi
  written_crate lib "${name}_bound" "$bound" "${crates[@]}"
  note_bound "$name" "$answers"
  proved[$name]=1
}

bound_files() {
  local name="$1" bound="$2" line
  local -a files=(src/lib.rt specs/Lib.antt proofs/Lib.antt proofs/Invariants.antt)
  for line in "${files[@]}"; do : > "$bound/$line"; done
  while IFS= read -r line; do
    if [[ "$line" == "(closure "* ]]; then
      files=("${files[@]:1}")
    else
      printf '%s\n' "$line" >> "$bound/${files[0]}"
    fi
  done < <(ask_all_about "$name" "bound $name source" "closure $name" "bound $name specs" "closure $name" \
    "bound $name proofs" "closure $name" "bound $name invariants")
  [ "${#files[@]}" -eq 1 ] || fail "$name: the engine did not answer what its bound is"
}

write_bound() {
  local name="$1" bound="$2" part
  rm -rf "$bound" "$bound.key"
  mkdir -p "$bound/src" "$bound/specs" "$bound/proofs"
  bound_files "$name" "$bound"
  [ -s "$bound/proofs/Invariants.antt" ] || rm "$bound/proofs/Invariants.antt"
  for part in src/lib.rt specs/Lib.antt proofs/Lib.antt; do
    ! refused "$(head -n 1 "$bound/$part")" || fail "$name: $(cat "$bound/$part")"
  done
  bound_effects "$bound" "$name"
}

bear_witness() {
  crate lib cli "$root/framework/filter"
  crate bin witness "$root/framework/witness" cli
  open_toolchain
  link_crates witness "$@" cli witness > /dev/null
}

is_judged() {
  local name
  for name in "$@"; do
    [ -z "${judged[$name]:-}" ] || continue
    [ -f "$home/linked/$name" ] && [[ "$(< "$home/linked/$name")" == *"$(stamp_at "$name")"* ]] || return 1
    judged[$name]=1
  done
}

mark_judged() {
  local name
  mkdir -p "$home/linked"
  for name in "$@"; do
    is_judged "$name" || stamp_at "$name" >> "$home/linked/$name"
  done
}

has_verdict() {
  is_judged "${@:2}" || [ "$(cat "$home/linked/$1" 2> /dev/null || true)" = "$(older_stamp_of "$root/framework/witness" "${@:2}")" ]
}

judge_together() {
  local name part
  local -a batch=() crates=() below=()
  local -A seen=()
  [ "$#" -gt 1 ] || return 0
  crate lib cli "$root/framework/filter"
  crate bin witness "$root/framework/witness" cli
  for name in "$@" ""; do
    if [ -n "$name" ]; then
      prove_package "$name"
      bound_below "$name"
      ! has_verdict "$name" "${below[@]}" "${name}_bound" cli witness || continue
      batch+=("$name")
      for part in "${below[@]}" "${name}_bound"; do
        [ -z "${seen[$part]:-}" ] || continue
        seen[$part]=1
        crates+=("$part")
      done
      [ "${#batch[@]}" -ge "$judged_at_once" ] || continue
    fi
    if [ "${#batch[@]}" -gt 1 ]; then
      open_toolchain
      if (link_crates witness "${crates[@]}" cli witness) > /dev/null 2>&1; then mark_judged "${crates[@]}" cli witness; fi
    fi
    batch=() crates=() seen=()
  done
}

verify_package() {
  local name="$1"
  prove_package "$name"
  local -a below=()
  bound_below "$name"
  local -a crates=("${below[@]}")
  crate lib cli "$root/framework/filter"
  crate bin witness "$root/framework/witness" cli
  local -a all=("${crates[@]}" "${name}_bound" cli witness)
  if ! has_verdict "$name" "${all[@]}"; then
    open_toolchain
    link_crates witness "${all[@]}" > /dev/null
  fi
  mark_judged "${all[@]}"
  attest "$name" "$(stage_package "$name")" "${closure[@]:0:${#closure[@]}-1}"
  attest "${name}_bound" "$home/bound/${name}_bound" "${crates[@]}"
}

keep() {
  local out="$1" kind="$2" name="$3" source="$4"
  shift 4
  if [ ! -e "$out/crates/$name" ]; then
    cp -RL "$source" "$out/crates/$name"
    printf '%s\n' "$kind $name $*" >> "$out/order"
  fi
}

disclose() {
  local proofs="$1" message="$2" line goal="" module="" told=""
  while IFS= read -r line; do
    if [[ "$line" =~ ^error:\ \`([A-Za-z0-9_-]+)-goal\`\ is\ for\ whatever\ some\ types\ hide ]]; then
      goal="${BASH_REMATCH[1]}"
    elif [ -n "$goal" ] && [[ "$line" =~ ^\ +(from\ [A-Za-z0-9_.-]+\ use\ .*-Hidden)$ ]]; then
      module="${BASH_REMATCH[1]}"
      grep -qxF -- "$module" "$proofs" || sed -i "/^mod proofs /a $module" "$proofs"
    elif [ -n "$goal" ] && [[ "$line" =~ ^\ +\.\.\ [^⦃]*(⦃.*⦄)\ →\ \.\.$ ]]; then
      grep -q -- "^pub $goal {.*} : needs\." "$proofs" || return 1
      sed -i "s|^\(pub $goal {.*} : \)needs\.|\1${BASH_REMATCH[1]} → needs.|" "$proofs"
      goal=""
      told=1
    fi
  done < "$message"
  [ -n "$told" ]
}

disclosed_before() {
  known="$home/disclosed/$(sha256sum < "$1" | cut -d' ' -f1)"
  [ ! -f "$known" ] || cp "$known" "$1"
}

written_crate() {
  local proofs="$3/proofs/Lib.antt" status round message="$home/messages/$2" known told=""
  mkdir -p "$home/messages"
  disclosed_before "$proofs"
  for round in 1 2 3 4; do
    set +e
    (set -e; crate "$@") > "$message" 2>&1
    status=$?
    set -e
    [ "$status" -ne 0 ] || break
    told=1
    disclose "$proofs" "$message" || { cat "$message" >&2; exit 1; }
    mkdir -p "$home/disclosed"
    cp "$proofs" "$known"
  done
  crate "$@"
}

realize() {
  local name="$1" out="$2" reply package linked
  [[ "$name" =~ ^[a-z][a-z0-9_]*$ ]] || fail "a realized function needs a lowercase name"
  [ "$name" != evolve ] && { [ "$name" = chosen ] || ! reserved "$name"; } || fail "the name $name is reserved"
  [ ! -e "$out" ] || fail "$out already exists"
  reply="$(ask_engine realize "$name")"
  if refused "$reply"; then
    printf '%s\n' "$reply"
    explain "$reply"
    exit 1
  fi
  local -a packages=() deps=() below=()
  mapfile -t packages < <(printf '%s\n' "$reply" | words_of packages)
  for package in "${packages[@]}"; do
    closure_of "$package"
    [[ " ${closure[*]} " != *" $name "* ]] || fail "$name is the name of a package that this rests on"
  done
  mkdir -p "$out/crates"
  : > "$out/order"
  mind_what_is_kept "" "${packages[@]}"
  prove_ahead "${packages[@]}"
  for package in "${packages[@]}"; do
    prove_package "$package"
    closure_of "$package"
    keep "$out" lib "$package" "$(stage_package "$package")" "${closure[@]:0:${#closure[@]}-1}"
    bound_below "$package"
    keep "$out" lib "${package}_bound" "$home/bound/${package}_bound" "${below[@]}"
    deps+=("$package" "${package}_bound")
  done
  mkdir -p "$out/crates/$name/src" "$out/crates/$name/proofs"
  ask_engine emit "$name" source > "$out/crates/$name/src/lib.rt"
  ask_engine emit "$name" proofs > "$out/crates/$name/proofs/Lib.antt"
  ask_engine emit "$name" invariants > "$out/crates/$name/proofs/Invariants.antt"
  [ -s "$out/crates/$name/proofs/Invariants.antt" ] || rm "$out/crates/$name/proofs/Invariants.antt"
  bound_effects "$out/crates/$name" "${packages[@]}"
  written_crate lib "$name" "$out/crates/$name" "${deps[@]}"
  printf '%s\n' "lib $name ${deps[*]}" >> "$out/order"
  if printf '%s\n' "$reply" | grep -q '(program yes)'; then
    mkdir -p "$out/crates/${name}_program/src" "$out/crates/${name}_program/proofs"
    ask_engine emit "$name" program_source > "$out/crates/${name}_program/src/main.rt"
    ask_engine emit "$name" program_proofs > "$out/crates/${name}_program/proofs/Lib.antt"
    crate lib cli "$root/framework/filter"
    keep "$out" lib cli "$root/framework/filter"
    crate bin "${name}_program" "$out/crates/${name}_program" "${deps[@]}" "$name" cli
    printf '%s\n' "bin ${name}_program ${deps[*]} $name cli" >> "$out/order"
  fi
  if [ -z "$unlinked" ] && printf '%s\n' "$reply" | grep -q '(program yes)'; then
    open_toolchain
    linked="$(link_crates "${name}_program" "${deps[@]}" "$name" cli "${name}_program")"
    install -m 0755 "$linked" "$out/$name.run"
  elif [ -z "$unlinked" ]; then
    bear_witness "${deps[@]}" "$name"
  fi
  while read -r -a below; do
    attest "${below[1]}" "$out/crates/${below[1]}" "${below[@]:2}"
  done < "$out/order"
  cp "$problem_file" "$out/problem"
  [ -z "$log_file" ] || cp "$log_file" "$out/log"
  package_names | text_of > "$out/library"
  ask_engine plan > "$out/plan"
  ask_engine entries | tr -d '()' | tr ' ' '\n' | sed '1d;/^$/d' > "$out/entries"
  [ -n "$unlinked" ] || (cd "$out" && find . -type f ! -name record -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$out/record"
  printf '%s\n' "$reply"
  [ -z "$unlinked" ] || printf '(not linked, so it has no record: whoever links it has to have Rattle judge the whole)\n'
}

rebuild() {
  hold_home
  local out dest="$2" kind name deps last="" linked
  out="$(cd "$1" && pwd -P)"
  [ ! -e "$dest" ] || fail "$dest already exists"
  (cd "$out" && sha256sum -c --quiet record) || fail "$out differs from its record"
  permitted "$out/entries"
  mkdir -p "$work" "$home/stamps" "$dest"
  open_toolchain
  while read -r kind name deps; do
    [[ "$kind $name $deps" =~ ^(lib|bin)\ [a-z0-9_\ ]+$ ]] || fail "$out/order is malformed"
    crate "$kind" "$name" "$out/crates/$name" $deps
    attest "$name" "$out/crates/$name" $deps
    [ "$kind" != bin ] || last="$name $deps"
  done < "$out/order"
  if [ -n "$last" ]; then
    read -r name deps <<< "$last"
    linked="$(link_crates "$name" $deps "$name")"
    install -m 0755 "$linked" "$dest/${name%_program}.run"
    if cmp -s "$dest/${name%_program}.run" "$out/${name%_program}.run"; then
      printf '(rebuilt %s same)\n' "${name%_program}"
    else
      printf '(rebuilt %s differs)\n' "${name%_program}"
    fi
  else
    read -r kind name deps < <(tail -n 1 "$out/order")
    bear_witness $deps "$name"
    printf '(proved again)\n'
  fi
}

prover_fetch() {
  printf 'Rattle needs nothing beside its own toolchain\n'
}

declare_package() {
  fail "what a package of Rattle declares is written by hand"
}
