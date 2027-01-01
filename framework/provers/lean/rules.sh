#!/usr/bin/env bash

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -euo pipefail
  unset -f $(compgen -A function)
  root="$(cd -- "${0%/*}/../../.." && pwd -P)"
  host="$2"
  home="$3"
  lean_out="$4"
  fail() {
    printf 'evolve: %s\n' "$1" >&2
    exit 1
  }
  source "$root/framework/writes.sh"
fi
source "$root/framework/provers/lean/base.sh"
lean_grounds=""
lean_definers=""
lean_group_seconds="${EVOLVE_STAMP_AFTER:-300}"
waiting="${EVOLVE_WAITING:-}"
loaded_nothing=3
lean_loaded=""
comparing=()
summed=()
lends_nothing=""
copies=""
declare -gA lean_stamps=() lean_mades=() lean_files=() lean_texts=() lean_parts=() lean_belows=() lean_reach=() lean_reached=() lean_imports=()

learn_grounds() {
  [ -z "$lean_grounds" ] || return 0
  lean_identity > /dev/null
  learn_reach
  lean_grounds="$(lean_identity; printf '%s\n' "${lean_reach[/]:-}" "$lean_definitions"; cat "$lean_folder"/{Judge.lean,Compiled.lean,Export.lean,Lend.c,base.sh,rules.sh} "$root/framework/writes.sh" | sha256sum)"
  lean_definers="$(cat "$lean_folder"/{Elaborate.lean,Export.lean,Plain.lean,Values.lean,base.sh,rules.sh} | sha256sum)"
}

learn_reach() {
  local module sum
  lean_reach=()
  [ -n "$lean_base" ] || return 0
  while read -r module sum; do lean_reach[$module]="$sum"; done < "$home/lean_base/$lean_base/reach"
}

learn_reached() {
  local file line name
  local -A name_at=()
  while [ "$#" -gt 0 ]; do
    name_at[$2]="$1" lean_reached[$1]="" lean_imports[$1]=""
    shift 2
  done
  while IFS= read -r -d '' file && IFS= read -r line; do
    [[ "$line" =~ ^(public\ |private\ |meta\ )*import\ (all\ )?([A-Za-z0-9_.]+)[[:space:]]*(--.*)?$ ]] || continue
    name="${name_at[$file]}" line="${BASH_REMATCH[3]}"
    lean_imports[$name]+=" $line"
    [ -z "${lean_reach[$line]:-}" ] || lean_reached[$name]+="$line ${lean_reach[$line]}"$'\n'
  done < <(grep -HZE '^(public |private |meta )*import ' -- "${!name_at[@]}")
}

defines() {
  local text=""
  IFS= read -r -d '' text < "$1/package.evolve" || true
  [[ "$text" == *'(mean '* ]]
}

sum_up() {
  mapfile -d '' -t summed < <(sha256sum --zero -- "$@")
  [ "${#summed[@]}" -eq "$#" ] || leave_undecided "not every file of a package could be read"
}

learn_sums() {
  local name="$1" dir="$2" out="$3" sum file line
  local -a all=("$2"/{package.evolve,Lib.lean})
  lean_files[$name]="" lean_texts[$name]="" lean_parts[$name]=""
  for file in "$out".{text,definitions,values}; do [ ! -f "$file" ] || all+=("$file"); done
  sum_up "${all[@]}"
  learn_reached "$name" "$dir/Lib.lean"
  for line in "${summed[@]}"; do
    sum="${line%% *}" file="${line#*  }"
    case "$file" in
      "$dir"/*) lean_files[$name]+="$sum  ${file##*/}"$'\n' ;;
      *.text) lean_texts[$name]="$sum" ;;
      *) lean_parts[$name]+="$sum  ${file##*.}"$'\n' ;;
    esac
  done
}

in_rows() {
  local LC_ALL=C one at
  local -n row_of="$1"
  local -a sorted=()
  shift
  for one in "$@"; do
    for ((at = ${#sorted[@]}; at > 0; at--)); do [[ "${sorted[at - 1]}" > "$one" ]] || break; sorted[at]="${sorted[at - 1]}"; done
    sorted[at]="$one"
  done
  for one in "${sorted[@]}"; do printf '%s %s\n' "$one" "${row_of[$one]}"; done
}

made_rests() {
  local name="$1" dir="$2"
  shift 2
  printf '%s\n' "$lean_known" "${lean_reach[/]:-}" "$lean_definitions" "${lean_files[$name]}" "${lean_reached[$name]}"
  if defines "$dir"; then
    printf '%s\n' "$lean_definers"
    in_rows lean_mades "$@"
  else
    in_rows lean_texts "$@"
    in_rows lean_reached "$@"
  fi
}

stamp_rests() {
  local name="$1"
  shift
  printf '%s\n' "$lean_grounds" "${lean_mades[$name]}" "${lean_files[$name]}" "${lean_texts[$name]}" "${lean_parts[$name]}"
  in_rows lean_stamps "$@"
}

first_line() {
  line=""
  [ ! -f "$1" ] || IFS= read -r line < "$1" || true
}

is_attested() {
  local name="$1" dir="$2" out="$lean_out/$1/$1" line
  shift 2
  if [ -z "${lean_stamps[$name]:-}" ]; then
    learn_sums "$name" "$dir" "$out"
    lean_mades[$name]="$(made_rests "$name" "$dir" "$@" | digest)"
    lean_stamps[$name]="$(stamp_rests "$name" "$@" | digest)"
  fi
  first_line "$out.theorem"
  [ -n "${lean_texts[$name]}" ] && [ "$line" = "(verified $name)" ] || return 1
  first_line "$home/stamps/$name"
  [ -n "$line" ] && [ "$line" = "${lean_stamps[$name]}" ]
}

learn_digests() {
  local -n digest_of_each="$1"
  local line
  sum_up "$2"/*
  for line in "${summed[@]}"; do digest_of_each[${line##*/}]="${line%% *}"; done
}

learn_attested() {
  local place="$home/attested.$BASHPID" name one dir out line sum file more=1
  local -a all=() ready=() libs=()
  local -A dir_of=() uses_of_it=() of=() left=()
  while IFS=$'\t' read -r name dir line; do
    [ -f "$dir/package.evolve" ] && [ -f "$dir/Lib.lean" ] || continue
    out="$lean_out/$name/$name"
    libs+=("$name" "$dir/Lib.lean")
    dir_of[$name]="$dir" uses_of_it[$name]="$line" left[$name]=1
    lean_files[$name]="" lean_texts[$name]="" lean_parts[$name]=""
    for file in "$dir"/{package.evolve,Lib.lean} "$out".{text,definitions,values}; do [ ! -f "$file" ] || { all+=("$file"); of[$file]="$name"; }; done
  done
  [ "${#all[@]}" -gt 0 ] || return 0
  sum_up "${all[@]}"
  learn_reached "${libs[@]}"
  for line in "${summed[@]}"; do
    sum="${line%% *}" file="${line#*  }"
    name="${of[$file]:-}"
    [ -n "$name" ] || leave_undecided "the file $file has a name that cannot be read"
    case "$file" in
      */package.evolve | */Lib.lean) lean_files[$name]+="$sum  ${file##*/}"$'\n' ;;
      *.text) lean_texts[$name]="$sum" ;;
      *) lean_parts[$name]+="$sum  ${file##*.}"$'\n' ;;
    esac
  done
  while [ -n "$more" ]; do
    more="" ready=()
    for name in "${!left[@]}"; do
      for one in ${uses_of_it[$name]}; do [ -z "${left[$one]:-}" ] && [ -n "${lean_stamps[$one]:-}" ] || continue 2; done
      ready+=("$name")
    done
    [ "${#ready[@]}" -gt 0 ] || break
    more=1
    wrote mkdir -p "$place/made" "$place/stamp"
    for name in "${ready[@]}"; do made_rests "$name" "${dir_of[$name]}" ${uses_of_it[$name]} > "$place/made/$name"; done
    learn_digests lean_mades "$place/made"
    for name in "${ready[@]}"; do stamp_rests "$name" ${uses_of_it[$name]} > "$place/stamp/$name"; done
    learn_digests lean_stamps "$place/stamp"
    for name in "${ready[@]}"; do unset "left[$name]"; done
    rm -rf "$place"
  done
}

cut_out() {
  local from="$1" into="$2" status=0
  shift 2
  "$lean_programs/bin/Ask" cut "$from" "${@/#/$into.}" || status="$?"
  [ "$status" -ne "$undecided" ] || unwritten "$into"
  return "$status"
}

read_values() {
  local name="$1" stage="$2" status=0
  ! read_by_copy "$name" "$stage" || return 0
  collect "$stage/said" "$lean_file_at_most" read_package "$stage" "$stage/none" Values "$name" "source/Evolve/$name.lean" $(host_says base) || status=$?
  mind_end "$status" "the reading of package $name"
  [ "$status" -eq 0 ] || refuse "Lean refused package $name$([ "$status" -eq 2 ] || printf ' (status 1)')"
  cut_out "$stage/said" "$stage/written/$name" definitions values || refuse "Lean refused package $name: what its definitions say cannot be read"
}

compile_lean() {
  local name="$1" given="$2" stage="$home/lean/$1" used status=0 imports runs=""
  local -a words=()
  shift 2
  rm -rf "$stage"
  [ -f "$given/Lib.lean" ] || fail "the package $name has no Lib.lean"
  wrote mkdir -p "$stage/source/Evolve" "$stage/below/Evolve" "$stage/written"
  wrote cp -L "$given/Lib.lean" "$stage/source/Evolve/$name.lean"
  learn_imports "$given"
  if grep -qF Evolve "$given/Lib.lean"; then
    mind_compared
    for used in "$@"; do
      wrote cp -L "$(compiled_at "$used")" "$stage/below/Evolve/$used.olean"
      [ -f "$(compiled_at "$used").quiet" ] || runs=1
    done
  fi
  if [ -n "$lean_definitions" ]; then
    words+=(--strict)
    ! defines "$given" || read_values "$name" "$stage"
  fi
  [ -z "$(host_limit)" ] || words+=(--lemma "$(host_limit)")
  if ! compiled_by_copy "$name" "$given" "$stage" "${words[@]}"; then
    collect "$stage/said" "$lean_file_at_most" read_package "$stage" "$stage/below" Elaborate "$name" "source/Evolve/$name.lean" "${words[@]}" || status=$?
    mind_end "$status" "the compiling of package $name"
    cut_out "$stage/said" "$stage/written/$name" steps text olean || refuse "Lean refused package $name: what it gave out cannot be read"
  fi
  rm -f "$stage/said"
  tell_steps "$name" "$stage/written/$name.steps"
  [ "$status" -eq 0 ] && [ -s "$stage/written/$name.olean" ] && [ -s "$stage/written/$name.text" ] || refuse "Lean refused package $name (status 1)"
}

refuse() {
  is_still_there
  fail "$1"
}

is_still_there() {
  [ -f "$lean_programs/made" ] && { [ -z "$lean_base" ] || [ -f "$home/lean_base/$lean_base/around" ]; } || leave_undecided "what checks packages here was replaced meanwhile"
}

tell_steps() {
  local size
  [ -s "$2" ] || return 0
  size="$(stat -c %s "$2")"
  { if [ "$size" -le "$lean_says_at_most" ]; then cat "$2"; else head -c "$lean_says_at_most" "$2" | sed '$d'; fi; } \
    | LC_ALL=C tr -d '\000-\010\013-\037\177' | sed "s/^/(said $1) /"
  [ "$size" -le "$lean_says_at_most" ] || printf 'evolve: package %s says %s bytes about its steps, and only the first %s are shown\n' "$1" "$size" "$lean_says_at_most" >&2
}

take_kept() {
  local into="$home/lean/$1/written" part
  [ -s "$2.text" ] && [ -s "$2.olean" ] || return 1
  wrote mkdir -p "$into"
  wrote cp -pL "$2".{text,olean} "$into/"
  for part in definitions values; do [ ! -f "$2.$part" ] || wrote cp -pL "$2.$part" "$into/"; done
  is_as_written "$1"
}

is_as_written() {
  local said status=0 written="$home/lean/$1/written/$1"
  said="$(run_program "$home/lean/$1" "" Compiled "written/$1.olean" "written/$1.text" ${lean_imports[$1]} 2> /dev/null)" || status="$?"
  mind_end "$status" "the comparing of package $1"
  [ "$status" -eq 0 ] || return 1
  [ "$said" != "(the same)" ] || put "$written.olean.quiet" ""
  [[ "$said" == "(the same"* ]]
}

compare_written() {
  (is_as_written "$1" || refuse "Lean refused package $1: its compiled file holds something else than its text, or imports what no line of Lib.lean does, so nothing could rest on it. Write each import in a line of its own") &
  comparing+=("$!")
}

mind_compared() {
  local one status=0 worst=0
  for one in "${comparing[@]}"; do
    wait "$one" || status="$?"
    [ "$status" -eq 0 ] || worst="$status"
  done
  comparing=()
  [ "$worst" -eq 0 ] || exit "$worst"
}

end_comparing() {
  [ "${#comparing[@]}" -eq 0 ] || kill "${comparing[@]}" 2> /dev/null || true
  wait
}

host_limit() {
  [ -z "$host" ] || host_says lemma
}

compiled_at() {
  if [ -f "$home/lean/$1/written/$1.olean" ]; then printf '%s\n' "$home/lean/$1/written/$1.olean"; else printf '%s\n' "$lean_out/$1/$1.olean"; fi
}

lay_out() {
  local name="$1" from="$2" into="$home/lean_judged/$1" part
  wrote cp -L "$from.text" "$into.text"
  for part in definitions values; do
    [ ! -f "$into.$part" ] || rm -f "$into.$part"
    [ ! -f "$from.$part" ] || wrote cp -L "$from.$part" "$into.$part"
  done
}

plan() {
  printf '%s\n' "$1" >> "$home/lean_judged/plan" || unwritten "$home/lean_judged/plan"
}

plan_again() {
  wrote sed -i "s/^$1 .*/$1 =/" "$home/lean_judged/plan"
}

judge_lean() {
  local status=0
  collect "$home/lean_said" "$lean_file_at_most" run_program "$home/lean_judged" "" Judge $lake_word ${lean_definitions:+--plain} --compiled || status="$?"
  mind_end "$status" "the judge"
  return "$status"
}

could_be_loaded() {
  local -a roots=()
  learn_grounds
  printf '%s\n' "$lean_grounds" "$lean_definers" "${lean_programs##*/}" "$lean_base" "$EVOLVE_LEAN_DIR" "${lake_path/#":$home/lean_base"}"
  IFS=: read -r -a roots <<< "$EVOLVE_LEAN_DIR/lib/lean${lake_path/#":$home/lean_base/$lean_base/below"}"
  stat -L -c '%n %d %i %y %z' "${roots[@]}" || true
}

is_as_it_was() (
  lean_grounds="" lean_known="" base_recalled=""
  recall_base
  [ "$(could_be_loaded)" = "$(< "$waiting/loaded")" ]
)

start_lending() {
  local most="$1" free="$2" idle="$3" side key
  open_lean
  wrote mkdir -m 700 "$waiting"
  could_be_loaded > "$waiting/loaded" || unwritten "$waiting/loaded"
  wrote mkfifo "$waiting/wants" "$waiting/nap"
  exec 3<&0 5<> "$waiting/wants" 6> "$waiting/alive.now"
  flock 6
  wrote mv "$waiting/alive.now" "$waiting/alive"
  flock -u 9
  exec 9>&-
  set -m
  { while read -r _; do :; done; printf 'end\n' >&5; } <&3 3<&- 6>&- 2> /dev/null &
  while read -r side key <&5 && [ "$side" != end ]; do
    is_as_it_was || break
    if makes_room "$most" "$free" && put "$waiting/$key/used" ""; then lend_with "$side" "$key" "$idle" & else rm -rf "${waiting:?}/$key"; fi
  done
  for key in "$waiting"/*/group; do [ ! -f "$key" ] || end_group "$(< "$key")"; done
}

makes_room() {
  local last name free
  local -a all=()
  mapfile -t all < <(cd "$waiting" && ls -t -- */used 2> /dev/null)
  if [ "${#all[@]}" -ge "$1" ]; then
    last="$waiting/${all[-1]%/used}"
    [ -z "$(find "$last/used" -newermt '-10 seconds')" ] || return 1
    end_group "$(cat "$last/group" 2> /dev/null)"
    rm -rf "$last"
  fi
  while read -r name free _; do [ "$name" != MemAvailable: ] || break; done < /proc/meminfo
  [ "$((1024 * free))" -ge "$2" ]
}

end_group() {
  local leader=""
  [[ "$1" =~ ^[1-9][0-9]*$ ]] && [ "$1" -gt 1 ] || return 0
  leader="$(tr '\0' ' ' 2> /dev/null < "/proc/$1/cmdline")" 2> /dev/null || true
  [ -z "$leader" ] || [[ "$leader" == *" $waiting "* ]] || return 0
  kill -KILL -- "-$1" 2> /dev/null || true
}

lend_with() {
  local side="$1" own="$waiting/$2" group="$BASHPID" path="" status=0 watching
  local -a words=() lends=("$lean_programs/bin/Ask" open "$own" 5)
  trap '[ -z "${watching:-}" ] || kill "$watching" 2> /dev/null; rm -rf "$own"' EXIT
  exec 0<&3 3<&- 5>&- 6>&- 7>&- 8>&- > /dev/null 2> "$own/heard"
  { while read -r _; do :; done; end_group "$group"; } <&0 2> /dev/null &
  watching="$!"
  exec < /dev/null
  put "$own/group.now" "$group"
  wrote mv "$own/group.now" "$own/group"
  mapfile -t words < "$own/words"
  if [ "$side" = Elaborate ]; then path="$own/loads/below"; fi
  let_alone "$own/loads" "" "$path" "$lean_programs/bin/$side" -- "${words[@]}" --lend 5 "$3" || status="$?"
  [ "$status" -ne "$loaded_nothing" ] || : > "$own.useless"
  exit 0
}

is_lent() {
  [ -n "$waiting" ] && [ -z "$lends_nothing" ] || return 1
  [ -z "$lean_loaded" ] || return 0
  lends_nothing=1
  [ "$(stat -c '%u %a' "$waiting" 2> /dev/null)" = "$UID 700" ] || return 1
  [ -f "$waiting/alive" ] && ! flock -n -s "$waiting/alive" true || return 1
  lean_loaded="$(could_be_loaded)"
  [ "$lean_loaded" = "$(cat "$waiting/loaded" 2> /dev/null)" ] || return 1
  lends_nothing=""
}

want_copies() {
  local side="$1" fill="$2" key own
  shift 2
  key="$({ printf '%s\n' "$side" "$@"; cat; } | digest)"
  copies="$waiting/$key"
  [ ! -d "$copies" ] || return 0
  [ ! -f "$copies.useless" ] || { copies=""; return 1; }
  own="$waiting/new.$BASHPID"
  mkdir -p "$own/loads" && "$fill" "$own/loads" && printf '%s\n' "$@" > "$own/words" || { rm -rf "$own"; copies=""; return 1; }
  if mv -T "$own" "$copies" 2> /dev/null; then printf '%s %s\n' "$side" "$key" 1<> "$waiting/wants"; else rm -rf "$own"; fi
}

await_copies() {
  local ends=$((SECONDS + 30))
  until [ -S "$copies/asks" ]; do
    [ -d "$copies" ] && [ "$SECONDS" -lt "$ends" ] && ! flock -n -s "$waiting/alive" true || { copies=""; return 1; }
    read -r -t 0.02 <> "$waiting/nap" || true
  done
  { : > "$copies/used"; } 2> /dev/null || true
}

learn_imports() {
  local line
  imports=""
  while IFS= read -r line && [[ "$line" == "import "* ]]; do imports+="$line"$'\n'; done < "$1/Lib.lean"
}

ask_copy() {
  local from="$1" heard="$2"
  shift 2
  "$lean_programs/bin/Ask" ask "$from" "$lean_file_at_most" "$@" 2> "$heard" 3> "$heard.ended" || return 1
  IFS= read -r status < "$heard.ended"
}

heard_in() {
  if [ -s "$1" ]; then shortened < "$1" >&2; fi
}

fill_compiler() {
  mkdir -p "$1/source/Evolve" && cp -r "$stage/below" "$1/below" && printf '%s' "$imports" > "$1/source/Evolve/like.lean"
}

want_compiler() {
  local -a below=("$stage"/below/Evolve/*.olean)
  want_copies Elaborate fill_compiler like source/Evolve/like.lean "$@" \
    < <(printf '%s\n' "$imports"; [ ! -f "${below[0]}" ] || sha256sum "${below[@]}" | while read -r line; do printf '%s %s\n' "${line%% *}" "${line##*/}"; done)
}

want_reader() {
  want_copies Values fill_compiler like source/Evolve/like.lean $(host_says base) <<< "$imports"
}

read_by_copy() {
  local name="$1" stage="$2" status="" copies=""
  is_lent && want_reader && await_copies || return 1
  ask_copy "$copies" "$stage/heard" "source/Evolve/$name.lean" "$stage/source/Evolve/$name.lean" > "$stage/printed" 4> "$stage/said" && [ "$status" = 0 ] \
    && cut_out "$stage/said" "$stage/written/$name" definitions values
}

want_early() {
  local name dir below stage="$home/lean/early" imports copies
  local -a words=()
  is_lent || return 0
  [ -z "$(host_limit)" ] || words+=(--lemma "$(host_limit)")
  wrote mkdir -p "$stage/below/Evolve"
  while IFS=$'\t' read -r name dir below; do
    [ -f "$dir/Lib.lean" ] && [ -f "$dir/package.evolve" ] && [ ! -f "$home/stamps/$name" ] || continue
    learn_imports "$dir"
    [[ "$imports" != *"import Evolve."* ]] || continue
    want_compiler ${lean_definitions:+--strict} "${words[@]}" || true
    [ -z "$lean_definitions" ] || ! defines "$dir" || want_reader || true
  done
}

compiled_by_copy() {
  local name="$1" given="$2" stage="$3" written="$3/written/$1" status=""
  shift 3
  copies=""
  [ -z "$runs" ] && is_lent || return 1
  want_compiler "$@" || return 1
  await_copies || return 1
  ask_copy "$copies" "$stage/heard" "source/Evolve/$name.lean" "$given/Lib.lean" > "$stage/printed" 4> "$stage/said" && cut_out "$stage/said" "$written" steps text olean || return 1
  case "$status" in 0) [ -s "$written.text" ] && [ -s "$written.olean" ] ;; 1) [ ! -s "$written.text" ] && [ -s "$written.steps" ] ;; *) false ;; esac || return 1
  heard_in "$stage/printed"
  heard_in "$stage/heard"
}

has_verdict() {
  local line
  while IFS= read -r line; do [ "$line" != "(verified $1)" ] || return 0; done < "$home/lean_said"
  return 1
}

start_order() {
  [ -z "$lake_place" ] || open_lean
  learn_grounds
  rm -rf "$home"/{lean,lean_judged,lean_given}
  wrote mkdir -p "$home/lean" "$home/lean_judged" "$home/lean_given" "$home/stamps"
  wrote touch "$home/lean_judged/plan"
}

take_order() {
  local name dir below used out given part
  while IFS=$'\t' read -r name dir below; do
    [[ "$name" =~ ^[a-z][a-z0-9_]*$ ]] || fail "not the name of a package: $name"
    given="$home/lean_given/$name"
    [ ! -e "$given" ] || fail "$name is asked for twice"
    for used in $below; do [ -n "${lean_belows[$used]+there}" ] || fail "$name rests on $used, which was not named before it"; done
    lean_belows[$name]="$below"
    for part in package.evolve Lib.lean; do [ -f "$dir/$part" ] || fail "the package $name has no $part"; done
    wrote mkdir "$given"
    wrote cp -L "$dir"/{package.evolve,Lib.lean} "$given/"
    out="$lean_out/$name/$name"
    if is_attested "$name" "$given" $below; then
      lay_out "$name" "$out"
      plan "$name ="
      continue
    fi
    open_lean
    if [ -z "${anew:-}" ] && [ "$(cat "$out.made" 2> /dev/null)" = "${lean_mades[$name]}" ] && take_kept "$name" "$out"; then
      kept=1
    else
      compile_lean "$name" "$given" $below
      compare_written "$name"
    fi
    lay_out "$name" "$home/lean/$name/written/$name"
    learn_sums "$name" "$given" "$home/lean/$name/written/$name"
    lean_stamps[$name]="$(stamp_rests "$name" $below | digest)"
    wrote cp "$given/package.evolve" "$home/lean_judged/$name.evolve"
    plan "$name $name.evolve${below:+ $below}"
    fresh+=("$name")
    [ "$((SECONDS - group_began))" -lt "$lean_group_seconds" ] || settle_group
    [ -z "$again" ] || return 0
  done
}

settle_group() {
  local name out status=0
  [ "${#fresh[@]}" -gt 0 ] || return 0
  judge_lean || status=$?
  mind_compared
  if [ -n "$kept" ] && [ "$status" -ne 0 ]; then
    again=1
    return 0
  fi
  for name in "${fresh[@]}"; do has_verdict "$name" || refuse "Lean refused package $name (status $status)"; done
  for name in "${fresh[@]}"; do
    out="$lean_out/$name"
    rm -rf "$out" "$home/stamps/$name"
    wrote mkdir -p "$out"
    wrote cp -p "$home/lean/$name/written/$name".* "$out/"
    put "$out/$name.made" "${lean_mades[$name]}"
    put "$out/$name.theorem" "(verified $name)"
    put "$home/stamps/$name.taken" "${lean_stamps[$name]}"
    wrote mv -T "$home/stamps/$name.taken" "$home/stamps/$name"
    plan_again "$name"
  done
  fresh=() kept="" group_began="$SECONDS"
}

settle_order() {
  local kept="" again="" anew="" group_began="$SECONDS" order
  local -a fresh=()
  trap end_comparing EXIT
  order="$(cat)"
  start_order
  want_early <<< "$order"
  take_order <<< "$order"
  [ -n "$again" ] || settle_group
  if [ -n "$again" ]; then
    anew=1 again="" kept="" fresh=() group_began="$SECONDS"
    lean_belows=() lean_stamps=()
    start_order
    take_order <<< "$order"
    settle_group
  fi
  rm -rf "$home/lean_given"
}

declare_last() {
  local order last name dir below again="" kept="" group_began="$SECONDS"
  local -a fresh=()
  order="$(cat)"
  last="$(tail -n 1 <<< "$order")"
  start_order
  take_order < <(head -n -1 <<< "$order" | grep .)
  [ "${#fresh[@]}" -eq 0 ] || fail "${fresh[0]} is not proved"
  open_lean
  IFS=$'\t' read -r name dir below <<< "$last"
  compile_lean "$name" "$dir" $below
  lay_out "$name" "$home/lean/$name/written/$name"
  plan "$name -${below:+ $below}"
  judge_lean || refuse "Lean refused package $name"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  case "$1" in
    settle) settle_order ;;
    declare) declare_last ;;
    lend) waiting="$5" start_lending "${@:6}" ;;
    *) fail "rules.sh settles, declares or lends" ;;
  esac
fi
