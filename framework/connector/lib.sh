die() { echo "$1" >&2; exit 1; }

not_symlink() {
  local p="$1"
  while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  [ ! -L "$p" ]
}

check_tree() {
  local bad
  bad="$(find "$@" -not -type f -not -type d -print -quit)"
  [ -z "$bad" ] || die "disallowed file type: $bad"
}

copy_layer() {
  local src="$1" dst="$2" skip="${3:-}" rel
  local -a files=()
  (cd -- "$src" && find . -mindepth 1 -not -type d -print0) > "$work/.list"
  while IFS= read -r -d '' rel; do
    rel="${rel#./}"
    [ ! -L "$src/$rel" ] && [ -f "$src/$rel" ] || die "disallowed source entry: $src/$rel"
    [ "$rel" = "$skip" ] && continue
    [ ! -e "$dst/$rel" ] && [ ! -L "$dst/$rel" ] || die "overlapping source module: $rel"
    files+=("$rel")
  done < "$work/.list"
  rm -f "$work/.list"
  [ "${#files[@]}" -eq 0 ] || (cd -- "$src" && cp --parents -- "${files[@]}" "$dst/")
}

jq_array() {
  local -n _out="$1"
  local raw
  raw="$(jq -r --arg sdk "$sdk_dir" "$2" "$sdk_dir/release.json")"
  [ -n "$raw" ] || die "empty jq query result"
  mapfile -t _out <<< "$raw"
}

verify_pinned_sdk() {
  [ ! -L "$sdk_dir/release.json" ] && [ -f "$sdk_dir/release.json" ] || die "missing release.json in SDK"
  [ ! -L "$sdk_dir/rattle" ] && [ -f "$sdk_dir/rattle" ] && [ -x "$sdk_dir/rattle" ] || die "missing rattle compiler in SDK"
  check_tree "$sdk_dir"
  (
    cd -- "$sdk_dir"
    printf '%s\n' \
      "1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec  release.json" \
      "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  rattle" | sha256sum -c --quiet
    jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
  )
}

load_sdk_flags() {
  jq_array std_imports '.actions[0][7:11] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  jq_array std_codegen '.actions[0][11:15] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  jq_array theorem_common '.actions[1][7:-4] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  lib_crates="core,os,access,global,alloc,heap,std"
  bin_root="bazel-out/k8-fastbuild/bin"
}

run_step() {
  local log="$work/step.log"
  { printf '%q' "$sdk_dir/rattle"; printf ' %q' "$@"; printf '\n'; } >> "$work/build-commands.txt"
  if ! (cd -- "$work" && "$sdk_dir/rattle" "$@") > "$log" 2>&1; then cat "$log" >&2; return 1; fi
  [ ! -s "$log" ] || { cat "$log" >&2; die "unexpected diagnostic in compiler output"; }
}

collect_antt_tree() {
  local base="$1" prefix="$2" rel
  local -n _out="$3"
  [ -d "$work/$base" ] || return 0
  (cd -- "$work/$base" && find . -type f -name '*.antt' -print0 | LC_ALL=C sort -z) > "$work/.list"
  while IFS= read -r -d '' rel; do
    rel="${rel#./}"
    _out+=(--antt "${prefix}${rel}=${base}/${rel}")
  done < "$work/.list"
  rm -f "$work/.list"
}

collect_crate_specs() {
  local crate="$1"
  local -n _specs_out="$2"
  _specs_out=()
  collect_antt_tree "$crate/specs" "" "$2"
  collect_antt_tree "$crate/lemmas" "Lemmas/" "$2"
  if [ -f "$work/$crate/proofs/Impls.antt" ]; then
    _specs_out+=(--antt "../proofs/Impls.antt=$crate/proofs/Impls.antt")
  fi
  collect_antt_tree "$crate/proofs/Impls" "../proofs/Impls/" "$2"
}

collect_crate_proofs() {
  local crate="$1"
  local -n _proofs_out="$2"
  _proofs_out=()
  collect_antt_tree "$crate/proofs" "" "$2"
}

compile_lib() {
  local crate="$1"
  shift
  local out="$bin_root/$crate/$crate" src="$crate/src/lib.rt" dep
  local -a specs=() proofs=() dep_ifaces=() dep_codegen=() dep_contracts=()
  for dep in "$@"; do
    dep_ifaces+=(--interface "$bin_root/$dep/$dep.rti")
    dep_codegen+=(--codegen-interface "$bin_root/$dep/$dep.rtc")
    dep_contracts+=(--contracts "$bin_root/$dep/$dep.contracts")
  done
  collect_crate_specs "$crate" specs
  collect_crate_proofs "$crate" proofs
  run_step interface --crate-name "$crate" --threads 1 --output "$out.rti" "${std_imports[@]}" "${dep_ifaces[@]}" "$src"
  run_step bodies --crate-name "$crate" --threads 1 --output "$out.rtb" "${std_imports[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" --export-output "$out.rtg" "$src"
  run_step codegen-interface --crate-name "$crate" --threads 1 --output "$out.rtc" "${std_imports[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "$src"
  run_step contracts --crate-name "$crate" --threads 1 --library-crates "$lib_crates" --output "$out.contracts" "${theorem_common[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "${dep_contracts[@]}" "${specs[@]}" "$src"
  run_step theorem --crate-name "$crate" --threads 12 --library-crates "$lib_crates" --output "$out.theorem" "${theorem_common[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "${dep_contracts[@]}" --contracts "$out.contracts" "${proofs[@]}" "$src"
}

validate_implementation_key() {
  local key="$1"
  local impl_root="$repo_root/library/implementations"
  local cand_dir="$impl_root/$key"
  [[ "$key" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "invalid implementation KEY: $key"
  not_symlink "$repo_root/library" && [ -d "$repo_root/library" ] || die "invalid library directory"
  not_symlink "$impl_root" && [ -d "$impl_root" ] || die "missing library/implementations directory"
  not_symlink "$cand_dir" && [ -d "$cand_dir" ] || die "missing implementation directory: library/implementations/$key"
  check_tree "$cand_dir"
  [ ! -L "$cand_dir/src" ] && [ -d "$cand_dir/src" ] || die "missing src directory in implementation $key"
  [ ! -L "$cand_dir/src/lib.rt" ] && [ -f "$cand_dir/src/lib.rt" ] || die "missing src/lib.rt in implementation $key"
  [ ! -L "$cand_dir/proofs" ] && [ -d "$cand_dir/proofs" ] || die "missing proofs directory in implementation $key"
  [ ! -L "$cand_dir/proofs/Lib.antt" ] && [ -f "$cand_dir/proofs/Lib.antt" ] || die "missing proofs/Lib.antt in implementation $key"
  if [ -e "$cand_dir/specs" ] || [ -L "$cand_dir/specs" ]; then
    [ ! -L "$cand_dir/specs" ] && [ -d "$cand_dir/specs" ] || die "invalid specs path in implementation $key"
  fi
  if [ -e "$cand_dir/lemmas" ] || [ -L "$cand_dir/lemmas" ]; then
    [ ! -L "$cand_dir/lemmas" ] && [ -d "$cand_dir/lemmas" ] || die "invalid lemmas path in implementation $key"
  fi
}

assemble_cell_dir() {
  copy_layer "$repo_root/framework/contracts/cell/$1" "$work/cell/$1" "$2"
  copy_layer "$repo_root/library/$1" "$work/cell/$1" "$2"
}

prepare_connector_workspace() {
  local key="${1:-}"
  not_symlink "$repo_root/framework" && [ -d "$repo_root/framework" ] || die "invalid framework directory"
  not_symlink "$repo_root/framework/contracts" && [ -d "$repo_root/framework/contracts" ] || die "invalid framework/contracts directory"
  not_symlink "$repo_root/framework/connector" && [ -d "$repo_root/framework/connector" ] || die "invalid framework/connector directory"
  not_symlink "$repo_root/library" && [ -d "$repo_root/library" ] || die "invalid library directory"
  check_tree \
    "$repo_root/framework/contracts/cell" \
    "$repo_root/library/src" \
    "$repo_root/library/specs" \
    "$repo_root/library/proofs" \
    "$repo_root/framework/connector"

  mkdir -p "$work/cell/"{src,specs,proofs} "$work/connector/"{src,proofs} \
    "$work/$bin_root/"{cell,connector}

  assemble_cell_dir src lib.rt
  { head -n 1 "$repo_root/library/src/lib.rt"; cat "$repo_root/framework/contracts/cell/src/lib.rt"; tail -n +2 "$repo_root/library/src/lib.rt"; } > "$work/cell/src/lib.rt"
  assemble_cell_dir specs Lib.antt
  cat "$repo_root/framework/contracts/cell/specs/Lib.antt" "$repo_root/library/specs/Lib.antt" > "$work/cell/specs/Lib.antt"
  assemble_cell_dir proofs Lib.antt
  cp -- "$repo_root/library/proofs/Lib.antt" "$work/cell/proofs/Lib.antt"

  if [ -n "$key" ]; then
    validate_implementation_key "$key"
    local cand_dir="$repo_root/library/implementations/$key"
    mkdir -p "$work/candidate/"{src,proofs} "$work/$bin_root/candidate"
    copy_layer "$cand_dir/src" "$work/candidate/src"
    copy_layer "$cand_dir/proofs" "$work/candidate/proofs"
    if [ -d "$cand_dir/specs" ]; then
      mkdir -p "$work/candidate/specs"
      copy_layer "$cand_dir/specs" "$work/candidate/specs"
    fi
    if [ -d "$cand_dir/lemmas" ]; then
      mkdir -p "$work/candidate/lemmas"
      copy_layer "$cand_dir/lemmas" "$work/candidate/lemmas"
    fi
    copy_layer "$repo_root/framework/connector/candidate/src" "$work/connector/src"
    copy_layer "$repo_root/framework/connector/candidate/proofs" "$work/connector/proofs"
    connector_crates=(cell candidate connector)
  else
    copy_layer "$repo_root/framework/connector/bootstrap/src" "$work/connector/src"
    copy_layer "$repo_root/framework/connector/bootstrap/proofs" "$work/connector/proofs"
    connector_crates=(cell connector)
  fi
}

compile_connector_stack() {
  local key="${1:-}"
  compile_lib cell
  if [ -n "$key" ]; then
    compile_lib candidate cell
    compile_lib connector cell candidate
  else
    compile_lib connector cell
  fi
  connector_dep_ifaces=(--interface "$bin_root/cell/cell.rti" --interface "$bin_root/connector/connector.rti")
  connector_dep_codegen=(--codegen-interface "$bin_root/cell/cell.rtc" --codegen-interface "$bin_root/connector/connector.rtc")
  connector_dep_contracts=(--contracts "$bin_root/cell/cell.contracts" --contracts "$bin_root/connector/connector.contracts")
}

run_verdict() {
  local main_crate="$1"
  shift
  local crates_json
  crates_json="$(printf '%s\n' "$@" | jq -R . | jq -s .)"
  local -a verdict_args=()
  local raw
  raw="$(jq -r --arg sdk "$sdk_dir" --arg main "$main_crate" --argjson crates "$crates_json" '
    .actions[2] | reduce .[] as $i ([];
      if $i == "candidate" then . + [$main]
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.verdict" then
        . + ["bazel-out/k8-fastbuild/bin/\($main)/\($main).verdict"]
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.rtb" then
        . + ($crates | to_entries | map(
          (if .key == 0 then [] else ["--bodies"] end) +
          ["bazel-out/k8-fastbuild/bin/\(.value)/\(.value).rtb"]
        ) | add)
      elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.theorem" then
        . + ($crates | map("bazel-out/k8-fastbuild/bin/\(.)/\(.).theorem"))
      else . + [$i] end
    ) | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/k8-fastbuild/bin/external/|external/)"; "\(.p)\($sdk)/\(.q)"))[]
  ' "$sdk_dir/release.json")"
  [ -n "$raw" ] || die "empty verdict args"
  mapfile -t verdict_args <<< "$raw"
  run_step "${verdict_args[@]}"
}
