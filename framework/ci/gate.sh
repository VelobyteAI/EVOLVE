#!/usr/bin/env bash
set -euo pipefail

die() {
  echo "$1" >&2
  exit 1
}

usage() {
  echo "usage: $0 classify BASE HEAD | $0 preflight BASE HEAD | $0 verify BASE HEAD OUT deadlineEpoch" >&2
  exit 2
}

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

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../.." && pwd)"
not_symlink "$script_dir/git_io.sh" && [ -f "$script_dir/git_io.sh" ] || die "missing git_io.sh"
not_symlink "$script_dir/source_common.sh" && [ -f "$script_dir/source_common.sh" ] || die "missing source_common.sh"
not_symlink "$script_dir/receipt_io.mjs" && [ -f "$script_dir/receipt_io.mjs" ] || die "missing receipt_io.mjs"
source "$script_dir/git_io.sh"
source "$script_dir/source_common.sh"

PIN_RELEASE_SHA="1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec"
PIN_RATTLE_SHA="f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
PIN_SRC_SHA="4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0"

GATE_TMP_FILE=""
GATE_WORK_DIR=""

cleanup_gate() {
  [ -z "$GATE_TMP_FILE" ] || rm -f -- "$GATE_TMP_FILE"
  [ -z "$GATE_WORK_DIR" ] || rm -rf -- "$GATE_WORK_DIR"
}
trap cleanup_gate EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cmd_classify() {
  [ "$#" -eq 2 ] || usage
  local base_ref="$1" head_ref="$2"
  local base_oid="" head_oid=""
  local diff_file meta path old_mode new_mode old_sha new_sha status extra_path
  local count=0 all_impl=1

  git_io_verify_repo "$repo_root"
  git_io_resolve_ancestral_pair "$repo_root" "$base_ref" "$head_ref" base_oid head_oid

  diff_file="$(mktemp "${TMPDIR:-/tmp}/evolve-classify.XXXXXX")"
  GATE_TMP_FILE="$diff_file"
  git_io_diff_raw "$repo_root" "$base_oid" "$head_oid" "$diff_file"

  while IFS= read -r -d '' meta; do
    IFS= read -r -d '' path || die "malformed git diff record"
    meta="${meta#:}"
    IFS=' ' read -r old_mode new_mode old_sha new_sha status <<< "$meta"
    count=$((count + 1))
    case "$status" in
      R*|C*)
        IFS= read -r -d '' extra_path || die "malformed git rename record"
        [[ "$path" == library/implementations/* ]] || all_impl=0
        [[ "$extra_path" == library/implementations/* ]] || all_impl=0
        ;;
      *)
        [[ "$path" == library/implementations/* ]] || all_impl=0
        ;;
    esac
  done < "$diff_file"

  if [ "$count" -gt 0 ] && [ "$all_impl" -eq 1 ]; then
    echo "implementation"
  else
    echo "framework"
  fi
}

remaining_budget() {
  local deadline="$1" now rem
  now="$(date +%s)"
  rem=$((deadline - now))
  [ "$rem" -gt 0 ] || die "deadline exceeded"
  echo "$rem"
}

run_with_deadline() {
  local deadline="$1"
  shift
  local rem
  rem="$(remaining_budget "$deadline")"
  timeout --signal=TERM --kill-after=5 "$rem" "$@"
}

verify_sdk_pins() {
  local sdk_dir="$1" src_tar="$2"
  not_symlink "$sdk_dir" && [ -d "$sdk_dir" ] || die "invalid SDK directory"
  not_symlink "$src_tar" && [ -f "$src_tar" ] || die "invalid source tarball"
  not_symlink "$sdk_dir/release.json" && [ -f "$sdk_dir/release.json" ] || die "missing release.json in SDK"
  not_symlink "$sdk_dir/rattle" && [ -f "$sdk_dir/rattle" ] && [ -x "$sdk_dir/rattle" ] || die "missing rattle compiler in SDK"
  check_tree "$sdk_dir"
  (
    cd -- "$sdk_dir"
    printf '%s\n' \
      "$PIN_RELEASE_SHA  release.json" \
      "$PIN_RATTLE_SHA  rattle" | sha256sum -c --quiet
    jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
  )
  printf '%s  %s\n' "$PIN_SRC_SHA" "$src_tar" | sha256sum -c --quiet
}

sanitize_credentials() {
  unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GIT_ASKPASS SSH_ASKPASS AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
}

prepare_out_dir() {
  local po_arg="$1"
  local -n _po_out_dir="$2"
  local po_clean="$po_arg" po_parent
  while [ "${#po_clean}" -gt 1 ] && [ "${po_clean%/}" != "$po_clean" ]; do po_clean="${po_clean%/}"; done
  [ -n "$po_clean" ] && [ "$po_clean" != "/" ] && not_symlink "$po_clean" || die "invalid OUT path"
  po_parent="$(dirname -- "$po_clean")"
  not_symlink "$po_parent" && [ -d "$po_parent" ] || die "invalid OUT parent directory"
  if [ -e "$po_clean" ]; then
    [ -d "$po_clean" ] || die "OUT exists and is not a directory"
  else
    mkdir -m 0700 -- "$po_clean"
  fi
  _po_out_dir="$(cd -- "$po_clean" && pwd)"
  [ ! -e "$_po_out_dir/before" ] && [ ! -L "$_po_out_dir/before" ] || die "OUT/before already exists"
  [ ! -e "$_po_out_dir/after" ] && [ ! -L "$_po_out_dir/after" ] || die "OUT/after already exists"
  [ ! -e "$_po_out_dir/measurement.json" ] && [ ! -L "$_po_out_dir/measurement.json" ] || die "OUT/measurement.json already exists"
  [ ! -e "$_po_out_dir/receipt.json" ] && [ ! -L "$_po_out_dir/receipt.json" ] || die "OUT/receipt.json already exists"
}

load_base_policy() {
  local lbp_base_oid="$1" lbp_work="$2"
  local lbp_file="$lbp_work/policy.json"
  git_io_export_file "$repo_root" "$lbp_base_oid" "framework/ci/policy.json" "$lbp_file"
  node "$script_dir/receipt_io.mjs" validate-policy --file "$lbp_file"
}

check_candidate_envelope() {
  local ce_base_oid="$1" ce_head_oid="$2" ce_work="$3" ce_policy_file="$4"
  local -n _ce_key_out="$5" _ce_wl_json_out="$6" _ce_mode_out="$7" _ce_manifest_out="$8"
  local ce_diff_file ce_tree_file ce_inspect_file ce_meta ce_path ce_old_mode ce_new_mode ce_old_sha ce_new_sha ce_status
  local ce_rel ce_key ce_sub ce_kind ce_size ce_total_bytes=0 ce_file_count=0 ce_src_count=0
  local ce_base_impl_info ce_base_key_info ce_entry ce_obj_type ce_obj_sha
  local ce_base_impl_tree_oid="" ce_impl_mode ce_impl_path
  local ce_head_key_info ce_head_pkg_mode ce_head_pkg_type ce_head_pkg_sha ce_head_pkg_path
  local ce_base_pkgs_file ce_base_pkg_mode ce_base_pkg_type ce_base_pkg_sha ce_base_pkg_key
  local ce_has_lib_rt=0 ce_has_proof_lib=0 ce_has_specs_or_lemmas=0
  local ce_max_files ce_max_file_bytes ce_max_total_bytes ce_max_manifest_bytes

  _ce_key_out=""
  _ce_wl_json_out=""
  _ce_mode_out=""
  _ce_manifest_out=""

  ce_max_files="$(jq -r '.limits.max_files' "$ce_policy_file")"
  ce_max_file_bytes="$(jq -r '.limits.max_file_bytes' "$ce_policy_file")"
  ce_max_total_bytes="$(jq -r '.limits.max_total_bytes' "$ce_policy_file")"
  ce_max_manifest_bytes="$(jq -r '.limits.max_manifest_bytes' "$ce_policy_file")"

  ce_diff_file="$ce_work/diff.raw"
  ce_tree_file="$ce_work/head-key.tree"
  ce_inspect_file="$ce_work/inspect.blob"

  git_io_diff_raw "$repo_root" "$ce_base_oid" "$ce_head_oid" "$ce_diff_file"

  local -a ce_added_paths=()
  local -a ce_added_subs=()
  local -a ce_added_shas=()
  local -a ce_added_kinds=()

  while IFS= read -r -d '' ce_meta; do
    IFS= read -r -d '' ce_path || die "malformed git diff record"
    ce_meta="${ce_meta#:}"
    IFS=' ' read -r ce_old_mode ce_new_mode ce_old_sha ce_new_sha ce_status <<< "$ce_meta"

    [ "$ce_status" = "A" ] || die "disallowed change status $ce_status at $ce_path"
    [[ "$ce_path" == library/implementations/* ]] || die "change outside library/implementations/: $ce_path"
    [ "$ce_new_mode" = "100644" ] || die "disallowed file mode $ce_new_mode at $ce_path"

    ce_rel="${ce_path#library/implementations/}"
    [[ "$ce_rel" == */* ]] || die "file directly under library/implementations/ disallowed: $ce_path"
    ce_key="${ce_rel%%/*}"
    ce_sub="${ce_rel#*/}"

    valid_key_name "$ce_key" || die "invalid implementation KEY: $ce_key"
    if [ -z "$_ce_key_out" ]; then
      _ce_key_out="$ce_key"
    elif [ "$_ce_key_out" != "$ce_key" ]; then
      die "multiple implementation keys changed: $_ce_key_out and $ce_key"
    fi

    classify_impl_relpath "$ce_sub" ce_kind || die "disallowed path in implementation envelope: $ce_path"
    case "$ce_sub" in
      src/lib.rt)
        ce_has_lib_rt=1
        ce_src_count=$((ce_src_count + 1))
        ;;
      src/*.rt)
        ce_src_count=$((ce_src_count + 1))
        ;;
      proofs/Lib.antt)
        ce_has_proof_lib=1
        ;;
      specs/*.antt|lemmas/*.antt)
        ce_has_specs_or_lemmas=1
        ;;
    esac

    ce_file_count=$((ce_file_count + 1))
    [ "$ce_file_count" -le "$ce_max_files" ] || die "too many files in implementation bundle (limit $ce_max_files)"

    ce_added_paths+=("$ce_path")
    ce_added_subs+=("$ce_sub")
    ce_added_shas+=("$ce_new_sha")
    ce_added_kinds+=("$ce_kind")
  done < "$ce_diff_file"

  [ "$ce_file_count" -gt 0 ] || die "no implementation files added"
  [ -n "$_ce_key_out" ] || die "missing implementation KEY"
  [ "$ce_src_count" -gt 0 ] || die "implementation bundle must include at least one src/*.rt file"

  ce_base_impl_info="$(git_io_tree_entry_info "$repo_root" "$ce_base_oid" "library/implementations")"
  if [ -n "$ce_base_impl_info" ]; then
    ce_impl_path="${ce_base_impl_info#*$'\t'}"
    ce_base_impl_info="${ce_base_impl_info%%$'\t'*}"
    IFS=' ' read -r ce_impl_mode ce_obj_type ce_base_impl_tree_oid <<< "$ce_base_impl_info"
    [ "$ce_impl_path" = "library/implementations" ] && [ "$ce_impl_mode" = "040000" ] && [ "$ce_obj_type" = "tree" ] || die "library/implementations in BASE is not a directory"
    [[ "$ce_base_impl_tree_oid" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || die "invalid library/implementations tree oid in BASE"
  fi

  ce_base_key_info="$(git_io_tree_entry_info "$repo_root" "$ce_base_oid" "library/implementations/$_ce_key_out")"
  [ -z "$ce_base_key_info" ] || die "implementation KEY already exists in BASE: $_ce_key_out"

  git_io_list_tree "$repo_root" "$ce_head_oid" "$ce_tree_file" "library/implementations/$_ce_key_out"
  local ce_tree_count=0 ce_size_tok
  local -A ce_tree_sizes=()
  while IFS= read -r -d '' ce_entry; do
    ce_meta="${ce_entry%%$'\t'*}"
    ce_path="${ce_entry#*$'\t'}"
    IFS=' ' read -r ce_new_mode ce_obj_type ce_obj_sha ce_size_tok <<< "$ce_meta"
    [ "$ce_obj_type" = "blob" ] || die "disallowed object type $ce_obj_type in $ce_path"
    [ "$ce_new_mode" = "100644" ] || die "disallowed mode $ce_new_mode in $ce_path"
    [[ "$ce_size_tok" =~ ^[0-9]+$ ]] || die "failed to read size for $ce_path"
    ce_tree_sizes["$ce_path"]="$ce_size_tok"
    ce_tree_count=$((ce_tree_count + 1))
  done < "$ce_tree_file"
  [ "$ce_tree_count" -eq "$ce_file_count" ] || die "HEAD subtree file count mismatch"

  local ce_i
  for ((ce_i = 0; ce_i < ce_file_count; ce_i++)); do
    ce_path="${ce_added_paths[$ce_i]}"
    ce_kind="${ce_added_kinds[$ce_i]}"
    ce_size="${ce_tree_sizes[$ce_path]:-}"
    [[ "$ce_size" =~ ^[0-9]+$ ]] || die "failed to read size for $ce_path"
    if [ "$ce_kind" = "json" ]; then
      [ "$ce_size" -le "$ce_max_manifest_bytes" ] || die "manifest.json exceeds limit ($ce_size > $ce_max_manifest_bytes)"
    else
      [ "$ce_size" -le "$ce_max_file_bytes" ] || die "file exceeds size limit ($ce_size > $ce_max_file_bytes): $ce_path"
    fi
    ce_total_bytes=$((ce_total_bytes + ce_size))
    [ "$ce_total_bytes" -le "$ce_max_total_bytes" ] || die "bundle exceeds total size limit ($ce_total_bytes > $ce_max_total_bytes)"
  done

  if [ -n "$ce_base_impl_tree_oid" ]; then
    ce_head_key_info="$(git_io_tree_entry_info "$repo_root" "$ce_head_oid" "library/implementations/$_ce_key_out")"
    [ -n "$ce_head_key_info" ] || die "missing implementation KEY in HEAD: $_ce_key_out"
    ce_head_pkg_path="${ce_head_key_info#*$'\t'}"
    ce_head_key_info="${ce_head_key_info%%$'\t'*}"
    IFS=' ' read -r ce_head_pkg_mode ce_head_pkg_type ce_head_pkg_sha <<< "$ce_head_key_info"
    [ "$ce_head_pkg_path" = "library/implementations/$_ce_key_out" ] && [ "$ce_head_pkg_mode" = "040000" ] && [ "$ce_head_pkg_type" = "tree" ] || die "implementation KEY in HEAD is not a directory: $_ce_key_out"
    [[ "$ce_head_pkg_sha" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || die "invalid package tree oid in HEAD: $_ce_key_out"
    ce_base_pkgs_file="$ce_work/base-impls.tree"
    git_io_list_tree_entries "$repo_root" "$ce_base_impl_tree_oid" "$ce_base_pkgs_file"
    while IFS= read -r -d '' ce_entry; do
      ce_meta="${ce_entry%%$'\t'*}"
      ce_base_pkg_key="${ce_entry#*$'\t'}"
      IFS=' ' read -r ce_base_pkg_mode ce_base_pkg_type ce_base_pkg_sha <<< "$ce_meta"
      if [ "$ce_base_pkg_mode" = "040000" ] && [ "$ce_base_pkg_type" = "tree" ] && [ "$ce_base_pkg_sha" = "$ce_head_pkg_sha" ]; then
        die "duplicate implementation package tree already exists in BASE under key: $ce_base_pkg_key"
      fi
    done < "$ce_base_pkgs_file"
  fi

  local ce_manifest_copy=""
  for ((ce_i = 0; ce_i < ce_file_count; ce_i++)); do
    ce_path="${ce_added_paths[$ce_i]}"
    ce_new_sha="${ce_added_shas[$ce_i]}"
    ce_kind="${ce_added_kinds[$ce_i]}"
    git_io_blob_to_file "$repo_root" "$ce_new_sha" "$ce_inspect_file"
    check_by_kind "$ce_kind" "$ce_inspect_file" "$ce_path"
    if [ "$ce_kind" = "json" ]; then
      ce_manifest_copy="$ce_work/manifest.json"
      cp -- "$ce_inspect_file" "$ce_manifest_copy"
    fi
  done
  rm -f -- "$ce_inspect_file"

  local -a ce_sel_args=(select-workload --policy "$ce_policy_file")
  if [ -n "$ce_manifest_copy" ]; then
    ce_sel_args+=(--manifest "$ce_manifest_copy")
  fi
  _ce_wl_json_out="$(node "$script_dir/receipt_io.mjs" "${ce_sel_args[@]}")"
  _ce_manifest_out="$ce_manifest_copy"

  local ce_caller ce_generator ce_base_root
  ce_caller="$(jq -r '.caller // empty' <<< "$_ce_wl_json_out")"
  ce_generator="$(jq -r '.generator' <<< "$_ce_wl_json_out")"
  [ -n "$(git_io_tree_entry_info "$repo_root" "$ce_base_oid" "$ce_generator")" ] || die "missing protected generator in BASE: $ce_generator"
  if [ -n "$ce_caller" ]; then
    [ -n "$(git_io_tree_entry_info "$repo_root" "$ce_base_oid" "$ce_caller/src/lib.rt")" ] || die "missing protected caller root in BASE: $ce_caller"
    ce_base_root="$ce_caller"
  else
    ce_base_root="library"
  fi

  if [ "$ce_has_lib_rt" -eq 1 ]; then
    [ "$ce_has_proof_lib" -eq 1 ] || die "crate candidate missing proofs/Lib.antt"
    _ce_mode_out="crate"
  else
    [ "$ce_has_specs_or_lemmas" -eq 0 ] || die "delta candidate may not add specs or lemmas"
    for ((ce_i = 0; ce_i < ce_file_count; ce_i++)); do
      ce_sub="${ce_added_subs[$ce_i]}"
      [ "$ce_sub" = "manifest.json" ] && continue
      [ "$ce_sub" != "proofs/Impls.antt" ] || die "delta candidate may not replace proofs/Impls.antt"
      [ -n "$(git_io_tree_entry_info "$repo_root" "$ce_base_oid" "$ce_base_root/$ce_sub")" ] || die "delta module does not exist in base crate: $ce_base_root/$ce_sub"
    done
    _ce_mode_out="delta"
  fi
}

cmd_preflight() {
  [ "$#" -eq 2 ] || usage
  local base_ref="$1" head_ref="$2"
  local base_oid="" head_oid="" key="" wl_json="" cand_mode="" manifest_copy=""
  local scratch_base="${TMPDIR:-/tmp}" work=""

  not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"
  git_io_verify_repo "$repo_root"
  git_io_resolve_ancestral_pair "$repo_root" "$base_ref" "$head_ref" base_oid head_oid
  [ "$base_oid" != "$head_oid" ] || die "BASE and HEAD must not be identical"

  work="$(mktemp -d "$scratch_base/evolve-preflight.XXXXXX")"
  GATE_WORK_DIR="$work"

  load_base_policy "$base_oid" "$work" >/dev/null
  check_candidate_envelope "$base_oid" "$head_oid" "$work" "$work/policy.json" key wl_json cand_mode manifest_copy

  jq -cn \
    --arg key "$key" \
    --arg mode "$cand_mode" \
    --argjson wl "$wl_json" \
    '{
      key: $key,
      mode: $mode,
      workload: $wl.workload,
      caller: $wl.caller,
      base_crate: $wl.base_crate,
      generator: $wl.generator,
      manifest_target_field: "workload"
    }'
}

cmd_verify() {
  [ "$#" -eq 4 ] || usage
  local base_ref="$1" head_ref="$2" out_arg="$3" deadline_arg="$4"
  local now effective_deadline rem max_budget_secs
  local base_oid="" head_oid="" base_tree="" head_tree="" out_dir=""
  local key="" wl_json="" cand_mode="" manifest_copy=""
  local scratch_base="${TMPDIR:-/tmp}" work=""
  local sdk_dest="" sdk_dir="" source_tar=""
  local build_before="" build_after="" measurement_json="" receipt_path="" subject_path="" observation_path=""
  local src_before="" src_after="" bench_tmp="" obs_js="$script_dir/observation_io.mjs"
  local bench_obs_json="" gate_stages="" t0="" b_side="" b_src="" b_out=""
  local -a build_args=()
  local workload_id="" caller_root="" policy_json=""

  not_symlink "$obs_js" && [ -f "$obs_js" ] || die "missing observation_io.mjs"
  [[ "$deadline_arg" =~ ^[0-9]+$ ]] && [ "$deadline_arg" -gt 0 ] || die "invalid deadlineEpoch: $deadline_arg"
  not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

  git_io_verify_repo "$repo_root"
  git_io_resolve_ancestral_pair "$repo_root" "$base_ref" "$head_ref" base_oid head_oid
  [ "$base_oid" != "$head_oid" ] || die "BASE and HEAD must not be identical"
  base_tree="$(git_io_commit_tree "$repo_root" "$base_oid")"
  head_tree="$(git_io_commit_tree "$repo_root" "$head_oid")"

  prepare_out_dir "$out_arg" out_dir
  build_before="$out_dir/before"
  build_after="$out_dir/after"
  measurement_json="$out_dir/measurement.json"
  receipt_path="$out_dir/receipt.json"
  subject_path="$out_dir/subject.json"
  observation_path="$out_dir/observation.json"
  [ ! -e "$subject_path" ] && [ ! -L "$subject_path" ] || die "OUT/subject.json already exists"
  [ ! -e "$observation_path" ] && [ ! -L "$observation_path" ] || die "OUT/observation.json already exists"

  work="$(mktemp -d "$scratch_base/evolve-gate.XXXXXX")"
  GATE_WORK_DIR="$work"
  bench_obs_json="$work/bench-observation.json"
  gate_stages="$work/gate-stages.tsv"
  printf 'gate\t%s\t0\n' "$(date +%s%3N)" > "$gate_stages"

  t0="$(date +%s%3N)"
  policy_json="$(load_base_policy "$base_oid" "$work")"
  max_budget_secs="$(jq -r '.limits.max_budget_secs' <<< "$policy_json")"
  now="$(date +%s)"
  effective_deadline="$deadline_arg"
  if [ "$((effective_deadline - now))" -gt "$max_budget_secs" ]; then
    effective_deadline=$((now + max_budget_secs))
  fi
  rem="$(remaining_budget "$effective_deadline")"

  check_candidate_envelope "$base_oid" "$head_oid" "$work" "$work/policy.json" key wl_json cand_mode manifest_copy
  workload_id="$(jq -r '.workload' <<< "$wl_json")"
  caller_root="$(jq -r '.caller // empty' <<< "$wl_json")"
  printf 'policy_and_envelope\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$gate_stages"

  rem="$(remaining_budget "$effective_deadline")"
  t0="$(date +%s%3N)"
  if [ -n "${EVOLVE_SDK_DIR:-}" ]; then
    sanitize_credentials
    not_symlink "$EVOLVE_SDK_DIR" && [ -d "$EVOLVE_SDK_DIR" ] || die "invalid EVOLVE_SDK_DIR"
    if [ -e "$EVOLVE_SDK_DIR/sdk" ]; then
      sdk_dir="$EVOLVE_SDK_DIR/sdk"
      source_tar="$EVOLVE_SDK_DIR/source.tar.gz"
    else
      sdk_dir="$EVOLVE_SDK_DIR"
      source_tar="${EVOLVE_RATTLE_SOURCE:-$EVOLVE_SDK_DIR/source.tar.gz}"
    fi
    verify_sdk_pins "$sdk_dir" "$source_tar"
  else
    not_symlink "$repo_root/framework/ci/sdk.sh" && [ -f "$repo_root/framework/ci/sdk.sh" ] || die "missing framework/ci/sdk.sh"
    sdk_dest="$work/sdk-dest"
    run_with_deadline "$effective_deadline" bash "$repo_root/framework/ci/sdk.sh" "$sdk_dest"
    sanitize_credentials
    sdk_dir="$sdk_dest/sdk"
    source_tar="$sdk_dest/source.tar.gz"
    verify_sdk_pins "$sdk_dir" "$source_tar"
  fi
  printf 'sdk_verified\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$gate_stages"

  t0="$(date +%s%3N)"
  src_before="$work/src-before"
  src_after="$work/src-after"
  mkdir -m 0700 -- "$src_before" "$src_after"
  git_io_export_tree "$repo_root" "$base_oid" "$src_before"
  cp -a -- "$src_before/." "$src_after/"
  git_io_export_tree "$repo_root" "$head_oid" "$src_after" "library/implementations/$key"
  check_tree "$src_before" "$src_after"
  printf 'export_trees\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$gate_stages"

  t0="$(date +%s%3N)"
  printf '%s\n' "$wl_json" > "$work/wl.json"
  run_with_deadline "$effective_deadline" node "$obs_js" emit-subject \
    --base "$base_oid" --head "$head_oid" --base-tree "$base_tree" --head-tree "$head_tree" --key "$key" --mode "$cand_mode" \
    --deadline "$effective_deadline" --policy-file "$work/policy.json" --wl-file "$work/wl.json" --src-before "$src_before" \
    --cand-dir "$src_after/library/implementations/$key" --sdk-release-sha "$PIN_RELEASE_SHA" --rattle-compiler-sha "$PIN_RATTLE_SHA" \
    --rattle-source-sha "$PIN_SRC_SHA" --out "$subject_path" >/dev/null
  printf 'subject_emitted\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$gate_stages"
  not_symlink "$subject_path" && [ -f "$subject_path" ] && [ -s "$subject_path" ] || die "missing subject.json"

  if [ -e "$src_after/library/implementations/$key/manifest.json" ]; then
    rm -f -- "$src_after/library/implementations/$key/manifest.json"
  fi

  for b_side in baseline candidate; do
    rem="$(remaining_budget "$effective_deadline")"
    if [ "$b_side" = "baseline" ]; then
      b_src="$src_before"; b_out="$build_before"; build_args=("$sdk_dir" "$source_tar" "$b_out")
      [ -z "$caller_root" ] || build_args=(--caller "$caller_root" "${build_args[@]}")
    else
      b_src="$src_after"; b_out="$build_after"
      if [ -n "$caller_root" ]; then
        build_args=(--caller "$caller_root" --candidate "library/implementations/$key" "$sdk_dir" "$source_tar" "$b_out")
      else
        build_args=("$sdk_dir" "$source_tar" "$b_out" "$key")
      fi
    fi
    not_symlink "$b_src/framework/entry/build.sh" && [ -f "$b_src/framework/entry/build.sh" ] || die "missing $b_side build.sh"
    t0="$(date +%s%3N)"
    (cd -- "$b_src" && TMPDIR="$work" run_with_deadline "$effective_deadline" bash "$b_src/framework/entry/build.sh" "${build_args[@]}")
    printf '%s_build\t%s\t%s\n' "$b_side" "$t0" "$(date +%s%3N)" >> "$gate_stages"
    not_symlink "$b_out/evolve" && [ -f "$b_out/evolve" ] && [ -s "$b_out/evolve" ] && [ -x "$b_out/evolve" ] || die "missing $b_side executable"
  done

  rem="$(remaining_budget "$effective_deadline")"
  not_symlink "$src_before/framework/bench/run_paired.sh" && [ -f "$src_before/framework/bench/run_paired.sh" ] || die "missing framework/bench/run_paired.sh"
  bench_tmp="$work/bench-tmp"
  mkdir -m 0700 -- "$bench_tmp"
  t0="$(date +%s%3N)"
  (
    cd -- "$src_before"
    BENCH_TMP="$bench_tmp" \
    POLICY_FILE="$work/policy.json" \
    WORKLOAD_ID="$workload_id" \
    DEADLINE_SECS="$rem" \
    BASELINE="$build_before/evolve" \
    CANDIDATE="$build_after/evolve" \
    OUT="$measurement_json" \
    BENCH_OBS_OUT="$bench_obs_json" \
    run_with_deadline "$effective_deadline" bash "$src_before/framework/bench/run_paired.sh" "$build_before/evolve" "$build_after/evolve"
  )
  printf 'benchmark\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$gate_stages"
  not_symlink "$measurement_json" && [ -f "$measurement_json" ] && [ -s "$measurement_json" ] || die "missing measurement.json"
  not_symlink "$bench_obs_json" && [ -f "$bench_obs_json" ] && [ -s "$bench_obs_json" ] || die "missing bench-observation.json"

  rem="$(remaining_budget "$effective_deadline")"
  not_symlink "$src_before/framework/ci/authorize.sh" && [ -f "$src_before/framework/ci/authorize.sh" ] || die "missing framework/ci/authorize.sh"
  (
    cd -- "$src_before"
    EVOLVE_REPO_ROOT="$repo_root" \
    EVOLVE_SRC_BEFORE="$src_before" \
    EVOLVE_SRC_AFTER="$src_after" \
    EVOLVE_SDK_DIR="$sdk_dir" \
    EVOLVE_RATTLE_SOURCE="$source_tar" \
    EVOLVE_MANIFEST_FILE="$manifest_copy" \
    EVOLVE_SUBJECT_FILE="$subject_path" \
    EVOLVE_GATE_STAGES_FILE="$gate_stages" \
    EVOLVE_BENCH_OBS_FILE="$bench_obs_json" \
    EVOLVE_OBSERVATION_OUT="$observation_path" \
    run_with_deadline "$effective_deadline" bash "$src_before/framework/ci/authorize.sh" \
      "$base_oid" "$head_oid" "$key" "$build_before" "$build_after" "$measurement_json" "$receipt_path" "$effective_deadline"
  )
  not_symlink "$receipt_path" && [ -f "$receipt_path" ] && [ -s "$receipt_path" ] || die "missing receipt.json"
  not_symlink "$observation_path" && [ -f "$observation_path" ] && [ -s "$observation_path" ] || die "missing observation.json"
  remaining_budget "$effective_deadline" >/dev/null
}

[ "$#" -ge 1 ] || usage
subcmd="$1"
shift
case "$subcmd" in
  classify)
    cmd_classify "$@"
    ;;
  preflight)
    cmd_preflight "$@"
    ;;
  verify)
    cmd_verify "$@"
    ;;
  *)
    usage
    ;;
esac
