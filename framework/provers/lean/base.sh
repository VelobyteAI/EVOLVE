#!/usr/bin/env bash

lean_version=4.37.1
lean_archive_sha=dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1
lean_folder="$root/framework/provers/lean"
lean_says_at_most=1048576
lean_file_at_most=268435456
lean_ready=""
lake_path=""
lake_word=""
lake_beside=()
lean_base=""
base_recalled=""
base_lacks=""
lean_programs=""
lends=()
lean_known=""
lean_says=""
isolates=""
lake_place="$([ -z "$host" ] || host_says lake)"
lean_definitions="$([ -z "$host" ] || host_says definitions)"
[ -z "$lake_place" ] || lake_place="$host/$lake_place"

lean_wanted() {
  if [ -n "$lake_place" ]; then sed 's/.*:v\{0,1\}//' "$lake_place/lean-toolchain"; else printf '%s\n' "$lean_version"; fi
}

lake_paths() {
  local one here paths
  here="$(cd "$lake_place" && pwd -P)"
  lean_identity
  paths="$(cd "$lake_place" && PATH="$(dirname "$1"):$PATH" "$1" env printenv LEAN_SYSROOT LEAN_PATH)" || fail "lake env does not work in $lake_place, so build that project first"
  printf '%s\n' "${paths%%$'\n'*}"
  while IFS= read -r one; do
    [ ! -d "$one" ] || [[ "$one" == "$here/.lake/build/"* ]] || (cd "$one" && pwd -P)
  done < <(tr ':' '\n' <<< "${paths#*$'\n'}")
}

open_lean() {
  local here
  local -a paths=()
  [ -z "$lean_ready" ] || return 0
  lean_identity > /dev/null
  if [ -n "$lake_place" ]; then
    [ -f "$lake_place/lean-toolchain" ] && [ -f "$lake_place/lake-manifest.json" ] || fail "$lake_place has no lean-toolchain and lake-manifest.json"
    here="$EVOLVE_LEAN_DIR/evolve.paths"
    if [ -f "$here" ] && [ "$(head -n 2 "$here")" = "$(lean_identity)" ]; then
      mapfile -t paths < "$here"
    else
      command -v lake > /dev/null || fail "no lake on the path, and no Lean for this project at $EVOLVE_LEAN_DIR; run: evolve toolchain $EVOLVE_LEAN_DIR"
      mapfile -t paths < <(lake_paths "$(command -v lake)")
      [ "${#paths[@]}" -gt 2 ] || exit 1
    fi
    EVOLVE_LEAN_DIR="${paths[2]}"
    learn_version
    [[ "$lean_says" == *"version $(lean_wanted),"* ]] || fail "the Lean at $EVOLVE_LEAN_DIR is not the one that $lake_place/lean-toolchain names"
    lake_path="$(printf ':%s' "${paths[@]:3}")"
    for here in "${paths[@]:3}"; do [[ "$here/" == "$(cd "$lake_place" && pwd -P)"/* ]] || lake_beside+=("$here"); done
    lake_word="--lake"
  else
    [ "$(cat "$EVOLVE_LEAN_DIR/evolve.pin" 2> /dev/null || true)" = "$lean_archive_sha" ] \
      || fail "no Lean $lean_version at $EVOLVE_LEAN_DIR; set EVOLVE_LEAN_DIR or run: evolve toolchain $EVOLVE_LEAN_DIR"
  fi
  lean_ready=1
  open_programs
  [ -z "$lake_place" ] || open_base
}

open_programs() {
  local one
  local -a libraries=()
  [ -d "$home/lean_programs" ] || wrote mkdir -p "$home/lean_programs"
  learn_version
  lean_programs="$home/lean_programs/$({ lean_identity; printf '%s\n' "$EVOLVE_LEAN_DIR" "$lean_says"; cat "$lean_folder"/{Export,Plain,Elaborate,Values,Judge,Base,Compiled}.lean "$lean_folder"/{Lend.c,base.sh}; } | digest)"
  for one in "$home/lean_programs"/*; do [ "$one" = "$lean_programs" ] || rm -rf "$one"; done
  [ ! -f "$lean_programs/made" ] || return 0
  rm -rf "$lean_programs"
  wrote mkdir -p "$lean_programs/EvolveProver" "$lean_programs/bin"
  printf '(compiles the programs of this prover once)\n' >&2
  wrote ln -s "$EVOLVE_LEAN_DIR/lib" "$lean_programs/lib"
  mapfile -t libraries < <(printf '%s\n' "$EVOLVE_LEAN_DIR"/lib/lean/lib{Init_,lean}shared*.so | while IFS= read -r one; do [ ! -f "$one" ] || printf '%s\n' "$one"; done)
  for one in Export Plain Elaborate Values Judge Base Compiled; do
    wrote cp "$lean_folder/$one.lean" "$lean_programs/EvolveProver/"
    made_program "$EVOLVE_LEAN_DIR/bin/lean" -R . -o "EvolveProver/$one.olean" -c "EvolveProver/$one.c" "EvolveProver/$one.lean"
  done
  wrote cp "$lean_folder/Lend.c" "$lean_programs/EvolveProver/"
  one=Ask
  made_program "$EVOLVE_LEAN_DIR/bin/leanc" -O1 -DASKS -o bin/Ask EvolveProver/Lend.c
  for one in Elaborate Values Judge Base Compiled; do
    made_program "$EVOLVE_LEAN_DIR/bin/leanc" -O1 -o "bin/$one" "EvolveProver/$one.c" \
      $(case "$one" in Elaborate | Compiled) printf '%s ' EvolveProver/{Export,Lend}.c ;; Values) printf '%s ' EvolveProver/{Export,Lend,Plain}.c ;; esac) "${libraries[@]}" "-Wl,-rpath,$EVOLVE_LEAN_DIR/lib/lean"
  done
  has_room || unwritten "$lean_programs"
  put "$lean_programs/made" ""
}

made_program() {
  confined "$lean_programs" "$lean_programs" "$lean_programs" "$@" > /dev/null || fail "the program $one of this prover does not compile with the Lean at $EVOLVE_LEAN_DIR"
}

shortened() {
  { head -c "$lean_says_at_most"; cat > /dev/null; } | sed 's/^(/ (/'
}

read_package() {
  local stage="$1" path="$2" one="$3"
  shift 3
  { alone "$stage" "" "$path" "$lean_programs/bin/$one" -- "$@" 4>&3 3>&- 5>&- 6>&- 7>&- 8>&- 9>&- 2>&1 | shortened >&2; } 3>&1
}

run_program() {
  local stage="$1" path="$2" one="$3"
  shift 3
  confined "$stage" "" "$path" "$lean_programs/bin/$one" -- "$@"
}

base_starts() {
  lean_identity
  cat "$lean_folder"/{Closure.lean,Base.lean,base.sh} | sha256sum
}

base_around() {
  printf '%s\n' "$@"
  find . -name '*.olean*' | LC_ALL=C sort
}

is_base_now() {
  local place="$1" built="$2" around="$3" starts="$4" one
  local -a lines=() sums=()
  [ -f "$place/checked" ] && [ -f "$place/rests" ] && [ -f "$place/reach" ] && [ "$(cat "$place/around" 2> /dev/null)" = "$around" ] || return 1
  mapfile -t lines < "$place/rests"
  [ "$(printf '%s\n' "${lines[@]:0:3}")" = "$starts" ] && [ "$(digest < "$place/rests")" = "${place##*/}" ] || return 1
  for one in "${lines[@]:3}"; do
    if [[ "$one" == *.lean ]]; then one="${one%%  *}  $lake_place/${one#*  }"; else one="${one%%  *}  $built/${one#*  }"; fi
    sums+=("$one")
  done
  printf '%s\n' "${sums[@]}" | sha256sum -c --status 2> /dev/null
}

base_now() {
  local built around place starts
  local -a modules=()
  mapfile -t modules < <(host_says base)
  starts="$(base_starts)"
  built="$(cd "$lake_place/.lake/build/lib/lean" 2> /dev/null && pwd -P)" || return 0
  around="$(cd "$built" && base_around "${modules[@]}" | digest)"
  for place in "$1"/lean_base/*/; do
    ! is_base_now "${place%/}" "$built" "$around" "$starts" || { place="${place%/}"; printf '%s\n' "${place##*/}"; return 0; }
  done
}

recall_base() {
  [ -z "$base_recalled" ] || return 0
  base_recalled=1
  [ -n "$(host_says base)" ] || return 0
  base_lacks=""
  lean_base="$(base_now "$home")"
  [ -n "$lean_base" ] || base_lacks="the base of this project was not checked here as it is now"
}

base_text() {
  local -a found=()
  mapfile -t found < <(cd "$lake_place" && find . -name .lake -prune -o -type f -path "*/${1//.//}.lean" -printf '%P\n')
  [ "${#found[@]}" -eq 1 ] || fail "$1 is in the base, and there are ${#found[@]} files in $lake_place that could be its text"
  printf '%s\n' "${found[0]}"
}

compiled_again() {
  local place="$1" one="$2" text="$3" path="${2//.//}" status=0
  local setup="$lake_place/.lake/build/ir/$path.setup.json"
  [ -f "$setup" ] || setup=""
  mkdir -p "$place/again/$(dirname "$path")"
  confined "$place" "$place/again" "$place/below" "$EVOLVE_LEAN_DIR/bin/lean" -R "$lake_place/${text%"$path.lean"}" -o "again/$path.olean" ${setup:+--setup "$setup"} "$lake_place/$text" > /dev/null 2>&1 || status="$?"
  if [ "$status" -eq 137 ] || [ "$status" -eq 143 ]; then printf '%s (status %s)\n' "$one" "$status" >> "$place/ended"
  elif cmp -s "$place/again/$path.olean" "$place/below/$path.olean"; then printf '%s\n' "$one" >> "$place/same"
  else printf '%s\n' "$one" >> "$place/other"; fi
  rm -f "$place/again/$path.olean"
}

compile_base_again() {
  local place="$1" one
  shift
  : > "$place/same"
  for one in "$@"; do
    [ "$(jobs -rp | wc -l)" -lt "${EVOLVE_THREADS:-$(nproc)}" ] || wait -n || true
    compiled_again "$place" "$one" "${texts[$one]}" &
  done
  wait
  [ ! -s "$place/ended" ] || leave_undecided "the base of this project was not checked, since Lean was ended from outside at $(tr '\n' ' ' < "$place/ended")"
  has_room || unwritten "$place"
  [ ! -s "$place/other" ] || fail "these modules of the base were not compiled from the text that is there now, so build the project again: $(LC_ALL=C sort "$place/other" | tr '\n' ' ')"
  are_all "$place/same" "$@" || leave_undecided "the base of this project was not checked: not every module was compiled again"
  rm -rf "$place/again"
}

are_all() {
  local file="$1"
  shift
  [ "$(LC_ALL=C sort "$file")" = "$(printf '%s\n' "$@" | LC_ALL=C sort)" ]
}

ask_base() {
  local place="$1" said="$1/answers" status=0
  shift
  collect "$place/answer" "$lean_says_at_most" run_program "$place" "$place/below" Base "$@" || status="$?"
  ! grep -q '^(refused ' "$place/answer" || fail "Lean's kernel does not accept the base of this project: $(grep '^(refused ' "$place/answer" | head -n 3)"
  [ "$status" -eq 0 ] || leave_undecided "the base of this project was not checked: a check of it ended without an answer (status $status)"
  cat "$place/answer" >> "$said" || unwritten "$said"
}

check_base() {
  local place="$1" one
  local -a apart=()
  shift
  : > "$place/answers" || unwritten "$place/answers"
  ask_base "$place" "$@"
  mapfile -t apart < <(sed -n 's/^(apart \(.*\))$/\1/p' "$place/answers")
  for one in "${apart[@]}"; do ask_base "$place" --apart "$one"; done
  ask_base "$place" --together "$@"
  put "$place/confirmed" "$(grep -v '^(apart ' "$place/answers")"
  mapfile -t apart < <(printf '(checked %s)\n' "$@"; printf '(together)\n')
  are_all "$place/confirmed" "${apart[@]}" || leave_undecided "the base of this project was not checked: the answers do not name every module once"
}

is_copied_right() {
  (cd "$1/below" && grep '\.olean' <<< "$2" | sha256sum -c --status)
}

reach_of_each() {
  local rests="$1" sum file line one
  local -a reached=()
  local -A compiled=() listed=() roots=()
  while read -r sum file; do
    [[ "$file" != *.olean* ]] || compiled[${file%%.olean*}]+=" $sum${file##*.olean}"
  done <<< "$rests"
  while IFS= read -r one; do listed[$one]=" listed"; done < <(host_says base)
  shift
  for line in "$@"; do roots[${line%%[. ]*}]=1; done
  printf '/ %s\n' "$(printf '%s\n' "${!roots[@]}" | LC_ALL=C sort | tr '\n' ' ')"
  for line in "$@"; do
    read -r -a reached <<< "${line#* }"
    sum="$(for one in "${reached[@]}"; do printf '%s%s%s\n' "$one" "${compiled[${one//.//}]}" "${listed[$one]:-}"; done | LC_ALL=C sort | digest)"
    printf '%s %s\n' "${line%% *}" "$sum"
  done
}

open_base() {
  local built one place rests reach
  local -a modules=() closure=() lines=()
  local -A texts=()
  mapfile -t modules < <(host_says base)
  [ "${#modules[@]}" -gt 0 ] || return 0
  recall_base
  if [ -z "$base_lacks" ]; then
    lake_path=":$home/lean_base/$lean_base/below$lake_path"
    return 0
  fi
  built="$(cd "$lake_place/.lake/build/lib/lean" 2> /dev/null && pwd -P)" || fail "$lake_place is not built, so its modules cannot be a base"
  mapfile -t lines < <(LEAN_PATH="$built$lake_path" "$EVOLVE_LEAN_DIR/bin/lean" --run "$lean_folder/Closure.lean" "$built" "${modules[@]}" | LC_ALL=C sort)
  [ "${#lines[@]}" -gt 0 ] || fail "the base of this project cannot be read"
  closure=("${lines[@]%% *}")
  for one in "${closure[@]}"; do texts[$one]="$(base_text "$one")" || exit 1; done
  rests="$(base_starts; for one in "${closure[@]}"; do sha256sum "$built/${one//.//}".olean* | sed "s|$built/||"; (cd "$lake_place" && sha256sum "${texts[$one]}"); done)"
  lean_base="$(digest <<< "$rests")"
  place="$home/lean_base/$lean_base"
  if [ ! -f "$place/checked" ]; then
    rm -rf "$home/lean_base"
    wrote mkdir -p "$place/below"
    for one in "${closure[@]}"; do
      wrote mkdir -p "$(dirname "$place/below/${one//.//}")"
      wrote cp "$built/${one//.//}".olean* "$(dirname "$place/below/${one//.//}")/"
    done
    printf '(checks the base of this project once: %s modules)\n' "${#closure[@]}" >&2
    is_copied_right "$place" "$rests" || leave_undecided "the base of this project changed while it was copied"
    compile_base_again "$place" "${closure[@]}"
    check_base "$place" "${closure[@]}"
    { is_copied_right "$place" "$rests" && (cd "$lake_place" && printf '%s\n' "$rests" | tail -n +4 | grep '\.lean$' | sha256sum -c --status); } \
      || leave_undecided "the base of this project changed while it was checked"
    wrote mv "$place/confirmed" "$place/checked"
  fi
  reach="$(reach_of_each "$rests" "${lines[@]}")"
  put "$place/reach" "$reach"
  put "$place/rests" "$rests"
  put "$place/around.now" "$(cd "$built" && base_around "${modules[@]}" | digest)"
  wrote mv "$place/around.now" "$place/around"
  base_lacks=""
  lake_path=":$place/below$lake_path"
}

lean_identity() {
  if [ -n "$lean_known" ]; then
    :
  elif [ -n "$lake_place" ]; then
    lean_known="$(cd "$lake_place" && sha256sum lean-toolchain lake-manifest.json)"
  else
    lean_known="$lean_archive_sha"
  fi
  printf '%s\n' "$lean_known"
}

learn_version() {
  local looks said="$home/lean_version"
  local -a lines=()
  [ -z "$lean_says" ] || return 0
  looks="$(stat -L -c '%n %d %i %s %y %z' "$EVOLVE_LEAN_DIR/bin/lean" "$EVOLVE_LEAN_DIR"/lib/lean/libleanshared*)" || fail "there is no Lean at $EVOLVE_LEAN_DIR"
  [ ! -f "$said" ] || mapfile -t lines < "$said"
  if [ "${#lines[@]}" -gt 1 ] && [ "$(printf '%s\n' "${lines[@]:1}")" = "$looks" ]; then
    lean_says="${lines[0]}"
  else
    lean_says="$("$EVOLVE_LEAN_DIR/bin/lean" --version)"
    put "$said" "$lean_says"$'\n'"$looks"
  fi
}

confined() {
  { alone "$@" 2>&1 >&3 3>&- 4>&- 5>&- 6>&- 7>&- 8>&- 9>&- | shortened >&2; } 3>&1
}

alone() {
  local ended=0
  let_alone "$@" || ended="$?"
  [ "$ended" -ne "$undecided" ] || ended=1
  return "$ended"
}

can_isolate() {
  [ -z "$isolates" ] || return 0
  if bwrap --unshare-all --ro-bind / / true 2> /dev/null; then isolates=yes; else isolates=no; fi
}

let_alone() {
  local stage="$1" writes="$2" path="$3$lake_path"
  local -a also=()
  local one
  shift 3
  [ -z "$lake_place" ] || also=(--ro-bind "$lake_place" "$lake_place")
  for one in "${lake_beside[@]}"; do also+=(--ro-bind "$one" "$one"); done
  [ ! -d "$lean_programs" ] || also+=(--ro-bind "$lean_programs" "$lean_programs")
  [ -z "$lean_base" ] || [ ! -d "$home/lean_base/$lean_base" ] || also+=(--ro-bind "$home/lean_base/$lean_base" "$home/lean_base/$lean_base")
  can_isolate
  if [ "$isolates" = yes ]; then
    "${lends[@]}" bwrap --unshare-all --die-with-parent --new-session --clearenv --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
      --symlink usr/lib64 /lib64 --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache --dev /dev --proc /proc --tmpfs /tmp \
      --ro-bind "$EVOLVE_LEAN_DIR" "$EVOLVE_LEAN_DIR" --ro-bind "$lean_folder" "$lean_folder" \
      "${also[@]}" --ro-bind "$stage" "$stage" ${writes:+--bind "$writes" "$writes"} --chdir "$stage" --setenv LEAN_PATH "$path" --setenv LEAN_ABORT_ON_PANIC 1 ${lends:+--remount-ro /dev --remount-ro /} "$@" < /dev/null
  elif [ -n "${EVOLVE_TRUST_LEAN:-}" ] && [ "${#lends[@]}" -eq 0 ]; then
    (cd "$stage" && LEAN_PATH="$path" LEAN_ABORT_ON_PANIC=1 "$@" < /dev/null)
  else
    fail "a Lean file can run programs while it is checked, so it is checked in isolation, and that cannot be had here. Install bubblewrap, or see docs/lean.md. If you trust every Lean file here, set EVOLVE_TRUST_LEAN=1"
  fi
}
