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
  raw="$(jq -r --arg sdk "$sdk_ref" "$2" "$sdk_dir/release.json")"
  [ -n "$raw" ] || die "empty jq query result"
  mapfile -t _out <<< "$raw"
}

verify_pinned_sdk() {
  not_symlink "$sdk_dir" && [ -d "$sdk_dir" ] || die "invalid SDK directory"
  [ ! -L "$sdk_dir/release.json" ] && [ -f "$sdk_dir/release.json" ] || die "missing release.json in SDK"
  [ ! -L "$sdk_dir/rattle" ] && [ -f "$sdk_dir/rattle" ] && [ -x "$sdk_dir/rattle" ] || die "missing rattle compiler in SDK"
  check_tree "$sdk_dir"
  (
    cd -- "$sdk_dir"
    printf '%s\n' \
      "1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec  release.json" \
      "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  rattle" | sha256sum -c --quiet
    jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
    diff <(jq -r '.files | keys[]' release.json | LC_ALL=C sort) \
      <(find . -type f ! -path ./release.json -printf '%P\n' | LC_ALL=C sort)
  )
  verified_sdk_dir="$sdk_dir"
}

load_sdk_flags() {
  sdk_ref="pinned-sdk"
  jq_array std_imports '.actions[0][7:11] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  jq_array std_codegen '.actions[0][11:15] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  jq_array theorem_common '.actions[1][7:-4] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
  lib_crates="core,os,access,global,alloc,heap,std"
  bin_root="bazel-out/k8-fastbuild/bin"
}

ensure_sdk_ref() {
  [ -n "${work:-}" ] && not_symlink "$work" && [ -d "$work" ] || die "invalid build workspace"
  [ -n "${sdk_dir:-}" ] && [ "${verified_sdk_dir:-}" = "$sdk_dir" ] || die "SDK must be verified before creating scratch reference"
  local ref_dir="$work/$sdk_ref" sub
  if [ "${sdk_ref_work:-}" = "$work" ] && [ ! -L "$ref_dir" ] && [ -d "$ref_dir" ]; then
    return 0
  fi
  [ ! -e "$ref_dir" ] && [ ! -L "$ref_dir" ] || die "unexpected $sdk_ref in workspace"
  mkdir -m 0700 -- "$ref_dir"
  for sub in bazel-out external; do
    if [ -e "$sdk_dir/$sub" ] || [ -L "$sdk_dir/$sub" ]; then
      not_symlink "$sdk_dir/$sub" && [ -d "$sdk_dir/$sub" ] || die "invalid $sub in SDK"
      ln -s -- "$sdk_dir/$sub" "$ref_dir/$sub"
    fi
  done
  sdk_ref_work="$work"
}

run_step() {
  ensure_sdk_ref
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
  run_step theorem --crate-name "$crate" --threads 6 --library-crates "$lib_crates" --output "$out.theorem" "${theorem_common[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "${dep_contracts[@]}" --contracts "$out.contracts" "${proofs[@]}" "$src"
}

run_verdict() {
  local main_crate="$1"
  shift
  local crates_json raw
  crates_json="$(printf '%s\n' "$@" | jq -R . | jq -s .)"
  local -a verdict_args=()
  raw="$(jq -r --arg sdk "$sdk_ref" --arg main "$main_crate" --argjson crates "$crates_json" '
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

write_proof_hashes() {
  local dst="$1"
  shift
  (cd -- "$work/$bin_root" && find "$@" -type f \( -name '*.theorem' -o -name '*.rtb' -o -name '*.rti' -o -name '*.rtc' -o -name '*.contracts' -o -name '*.verdict' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$dst"
  [ -s "$dst" ] || die "no proof artifacts hashed"
}
