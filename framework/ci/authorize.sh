#!/usr/bin/env bash
set -euo pipefail

[ "$#" -eq 8 ] || { echo "usage: $0 BASE HEAD KEY BUILD_BEFORE BUILD_AFTER MEASUREMENT_JSON RECEIPT_PATH DEADLINE_EPOCH" >&2; exit 2; }

die() {
  echo "$1" >&2
  exit 1
}

not_symlink() {
  local p="$1"
  while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  [ ! -L "$p" ]
}

resolve_out_file() {
  local raw="$1" label="$2"
  local -n _rof_parent="$3" _rof_abs="$4"
  local clean="$raw" parent
  while [ "${#clean}" -gt 1 ] && [ "${clean%/}" != "$clean" ]; do clean="${clean%/}"; done
  [ -n "$clean" ] && not_symlink "$clean" && [ ! -d "$clean" ] || die "invalid $label"
  if [ -e "$clean" ]; then
    [ -f "$clean" ] && [ ! -s "$clean" ] || die "$label already exists and is non-empty"
  fi
  parent="$(dirname -- "$clean")"
  not_symlink "$parent" && [ -d "$parent" ] || die "invalid $label parent directory"
  _rof_parent="$(cd -- "$parent" && pwd)"
  _rof_abs="$_rof_parent/$(basename -- "$clean")"
}

atomic_install() {
  local parent="$1" prefix="$2" dst="$3" label="$4"
  shift 4
  local tmp
  tmp="$(mktemp "$parent/.$prefix.XXXXXX")"
  if ! "$@" --out "$tmp" || ! chmod 0644 "$tmp" || ! mv -f -- "$tmp" "$dst"; then
    rm -f -- "$tmp"
    die "failed to write $label"
  fi
}

check_tree() {
  local bad
  bad="$(find "$@" -not -type f -not -type d -print -quit)"
  [ -z "$bad" ] || die "disallowed file type: $bad"
}

check_rel_no_symlinks() {
  local root="$1" rel="$2" cur="$1" seg
  local -a parts=()
  IFS='/' read -r -a parts <<< "$rel"
  for seg in "${parts[@]}"; do
    cur="$cur/$seg"
    not_symlink "$cur" || die "disallowed symlink in protected path: $rel"
  done
}

render_protected_file() {
  local src="$1" dst="$2" law_path="$3" call_target="${4:-}" content
  content="$(cat -- "$src")"
  content="${content//Rattle.cell.specs.SessionBody/$law_path}"
  if [ -n "$call_target" ]; then
    content="${content//cell::session::process_stream/$call_target}"
  fi
  printf '%s\n' "$content" > "$dst"
}

copy_tree_files() {
  local src="$1" dst="$2" skip="${3:-}" rel
  local -a files=()
  while IFS= read -r -d '' rel; do
    rel="${rel#./}"
    [ ! -L "$src/$rel" ] && [ -f "$src/$rel" ] || die "disallowed source entry: $src/$rel"
    [ "$rel" = "$skip" ] && continue
    [ ! -e "$dst/$rel" ] && [ ! -L "$dst/$rel" ] || die "overlapping source module: $rel"
    files+=("$rel")
  done < <(cd -- "$src" && find . -mindepth 1 -not -type d -print0)
  [ "${#files[@]}" -eq 0 ] || (cd -- "$src" && cp --parents -- "${files[@]}" "$dst/")
}

stage_expected_before() {
  local src_root="$1" dst_root="$2" caller_rel="$3" base_crate="$4" law_mod="$5" tar_path="$6"
  local call_target="cell::session::process_stream" f
  mkdir -p "$dst_root/$base_crate/"{src,specs,proofs} "$dst_root/connector/"{src,proofs} "$dst_root/entry/"{src,proofs} "$dst_root/cli"

  if [ -n "$caller_rel" ]; then
    local cdir="$src_root/$caller_rel"
    not_symlink "$cdir" && [ -d "$cdir" ] || die "missing caller crate directory: $caller_rel"
    check_tree "$cdir/src" "$cdir/specs" "$cdir/proofs"
    copy_tree_files "$cdir/src" "$dst_root/$base_crate/src"
    copy_tree_files "$cdir/specs" "$dst_root/$base_crate/specs"
    copy_tree_files "$cdir/proofs" "$dst_root/$base_crate/proofs"
    if [ -e "$cdir/lemmas" ] || [ -L "$cdir/lemmas" ]; then
      not_symlink "$cdir/lemmas" && [ -d "$cdir/lemmas" ] || die "invalid lemmas directory in caller crate"
      check_tree "$cdir/lemmas"
      mkdir -p "$dst_root/$base_crate/lemmas"
      copy_tree_files "$cdir/lemmas" "$dst_root/$base_crate/lemmas"
    fi
    call_target="${base_crate}::process_stream"
  else
    not_symlink "$src_root/library" && [ -d "$src_root/library" ] || die "missing library directory"
    not_symlink "$src_root/framework/contracts/cell" && [ -d "$src_root/framework/contracts/cell" ] || die "missing framework/contracts/cell directory"
    check_tree "$src_root/framework/contracts/cell" "$src_root/library/src" "$src_root/library/specs" "$src_root/library/proofs"
    copy_tree_files "$src_root/framework/contracts/cell/src" "$dst_root/$base_crate/src" "lib.rt"
    copy_tree_files "$src_root/library/src" "$dst_root/$base_crate/src" "lib.rt"
    { head -n 1 "$src_root/library/src/lib.rt"; cat "$src_root/framework/contracts/cell/src/lib.rt"; tail -n +2 "$src_root/library/src/lib.rt"; } > "$dst_root/$base_crate/src/lib.rt"
    copy_tree_files "$src_root/framework/contracts/cell/specs" "$dst_root/$base_crate/specs" "Lib.antt"
    copy_tree_files "$src_root/library/specs" "$dst_root/$base_crate/specs" "Lib.antt"
    cat "$src_root/framework/contracts/cell/specs/Lib.antt" "$src_root/library/specs/Lib.antt" > "$dst_root/$base_crate/specs/Lib.antt"
    copy_tree_files "$src_root/framework/contracts/cell/proofs" "$dst_root/$base_crate/proofs" "Lib.antt"
    copy_tree_files "$src_root/library/proofs" "$dst_root/$base_crate/proofs" "Lib.antt"
    cp -- "$src_root/library/proofs/Lib.antt" "$dst_root/$base_crate/proofs/Lib.antt"
  fi

  cp -a -- "$src_root/framework/connector/bootstrap/proofs/." "$dst_root/connector/proofs/"
  if [ "$law_mod" = "Rattle.cell.specs.SessionBody" ] && [ "$call_target" = "cell::session::process_stream" ]; then
    cp -a -- "$src_root/framework/connector/bootstrap/src/." "$dst_root/connector/src/"
  else
    render_protected_file "$src_root/framework/connector/bootstrap/src/lib.rt" "$dst_root/connector/src/lib.rt" "$law_mod" "$call_target"
  fi

  cp -a -- "$src_root/framework/entry/proofs/." "$dst_root/entry/proofs/"
  if [ "$law_mod" = "Rattle.cell.specs.SessionBody" ]; then
    cp -a -- "$src_root/framework/entry/src/." "$dst_root/entry/src/"
  else
    render_protected_file "$src_root/framework/entry/src/main.rt" "$dst_root/entry/src/main.rt" "$law_mod"
    while IFS= read -r -d '' f; do
      f="${f#./}"
      if grep -Fq "Rattle.cell.specs.SessionBody" "$dst_root/entry/proofs/$f"; then
        render_protected_file "$dst_root/entry/proofs/$f" "$dst_root/entry/proofs/$f" "$law_mod"
      fi
    done < <(cd -- "$dst_root/entry/proofs" && find . -type f -name '*.antt' -print0)
  fi

  local cli_member="rattle-3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/cli"
  local cli_paths=("$cli_member/src" "$cli_member/specs" "$cli_member/proofs")
  local tar_list line
  tar_list="$(tar -tvzf "$tar_path" "${cli_paths[@]}")"
  [ -n "$tar_list" ] || die "missing cli members in source archive"
  while IFS= read -r line; do
    [[ "$line" == [-d]* ]] || die "disallowed archive entry in source tarball: $line"
  done <<< "$tar_list"
  tar -xzf "$tar_path" -C "$dst_root/cli" --strip-components=5 "${cli_paths[@]}"
  check_tree "$dst_root"
}

unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GIT_ASKPASS SSH_ASKPASS AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN

base_arg="$1"
head_arg="$2"
key_arg="$3"
before_arg="$4"
after_arg="$5"
meas_arg="$6"
receipt_arg="$7"
deadline_arg="$8"

ci_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
default_repo_root="$(cd -- "$ci_dir/../.." && pwd)"
repo_root="${EVOLVE_REPO_ROOT:-$default_repo_root}"
git_io_sh="$ci_dir/git_io.sh"
helper_js="$ci_dir/receipt_io.mjs"
obs_js="$ci_dir/observation_io.mjs"
sandbox_js="$ci_dir/sandbox_exec.mjs"

not_symlink "$git_io_sh" && [ -f "$git_io_sh" ] || die "missing git_io.sh"
not_symlink "$helper_js" && [ -f "$helper_js" ] || die "missing receipt_io.mjs"
not_symlink "$sandbox_js" && [ -f "$sandbox_js" ] || die "missing sandbox_exec.mjs"
source "$git_io_sh"

PIN_RELEASE_SHA="1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec"
PIN_RATTLE_SHA="f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
PIN_SRC_SHA="4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0"

[[ "$base_arg" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || die "invalid BASE commit"
[[ "$head_arg" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || die "invalid HEAD commit"
[ "$base_arg" != "$head_arg" ] || die "BASE and HEAD must differ"
[[ "$key_arg" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] && [[ "$key_arg" != *..* ]] && [[ "$key_arg" != *. ]] || die "invalid KEY"
[[ "$deadline_arg" =~ ^[0-9]+$ ]] && [ "$deadline_arg" -gt 0 ] || die "invalid DEADLINE_EPOCH"
deadline_epoch="$deadline_arg"

remaining_seconds() {
  local now
  now="$(date +%s)"
  [ "$now" -lt "$deadline_epoch" ] || die "deadline exceeded"
  echo $((deadline_epoch - now))
}

remaining_seconds >/dev/null
node "$sandbox_js" check

sdk_env="${EVOLVE_SDK_DIR:-}"
[ -n "$sdk_env" ] && not_symlink "$sdk_env" && [ -d "$sdk_env" ] || die "invalid EVOLVE_SDK_DIR"
if [ -e "$sdk_env/sdk" ]; then
  sdk_dir="$(cd -- "$sdk_env/sdk" && pwd)"
  tar_file="$(cd -- "$sdk_env" && pwd)/source.tar.gz"
else
  sdk_dir="$(cd -- "$sdk_env" && pwd)"
  tar_env="${EVOLVE_RATTLE_SOURCE:-$sdk_dir/source.tar.gz}"
  not_symlink "$tar_env" && [ -f "$tar_env" ] || die "invalid EVOLVE_RATTLE_SOURCE"
  tar_file="$(cd -- "$(dirname -- "$tar_env")" && pwd)/$(basename -- "$tar_env")"
fi

not_symlink "$sdk_dir/release.json" && [ -f "$sdk_dir/release.json" ] || die "missing release.json in SDK"
not_symlink "$sdk_dir/rattle" && [ -f "$sdk_dir/rattle" ] && [ -x "$sdk_dir/rattle" ] || die "missing rattle compiler in SDK"
not_symlink "$tar_file" && [ -f "$tar_file" ] || die "missing source tarball"
check_tree "$sdk_dir"
(
  cd -- "$sdk_dir"
  printf '%s\n' \
    "$PIN_RELEASE_SHA  release.json" \
    "$PIN_RATTLE_SHA  rattle" | sha256sum -c --quiet
  jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
)
printf '%s  %s\n' "$PIN_SRC_SHA" "$tar_file" | sha256sum -c --quiet

[ -n "$before_arg" ] && not_symlink "$before_arg" && [ -d "$before_arg" ] || die "invalid BUILD_BEFORE directory"
[ -n "$after_arg" ] && not_symlink "$after_arg" && [ -d "$after_arg" ] || die "invalid BUILD_AFTER directory"
[ -n "$meas_arg" ] && not_symlink "$meas_arg" && [ -f "$meas_arg" ] || die "invalid MEASUREMENT_JSON file"

resolve_out_file "$receipt_arg" "RECEIPT_PATH" receipt_parent_abs receipt_abs

scratch_base="${TMPDIR:-/tmp}"
not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

before_dir="$(cd -- "$before_arg" && pwd)"
after_dir="$(cd -- "$after_arg" && pwd)"
[ "$before_dir" != "$after_dir" ] || die "BUILD_BEFORE and BUILD_AFTER must be distinct"
meas_file="$(cd -- "$(dirname -- "$meas_arg")" && pwd)/$(basename -- "$meas_arg")"

auth_work="$(mktemp -d "$scratch_base/evolve-auth.XXXXXX")"
auth_stages="$auth_work/auth-stages.tsv"
printf 'authorize\t%s\t0\n' "$(date +%s%3N)" > "$auth_stages"
cleanup() {
  rm -rf -- "$auth_work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

git_io_verify_repo "$repo_root"
resolved_base=""
resolved_head=""
git_io_resolve_ancestral_pair "$repo_root" "$base_arg" "$head_arg" resolved_base resolved_head
[ "$resolved_base" = "$base_arg" ] || die "BASE OID mismatch"
[ "$resolved_head" = "$head_arg" ] || die "HEAD OID mismatch"
base_tree="$(git_io_commit_tree "$repo_root" "$base_arg")"
head_tree="$(git_io_commit_tree "$repo_root" "$head_arg")"

if [ -n "${EVOLVE_SRC_BEFORE:-}" ] && [ -n "${EVOLVE_SRC_AFTER:-}" ]; then
  not_symlink "$EVOLVE_SRC_BEFORE" && [ -d "$EVOLVE_SRC_BEFORE" ] || die "invalid EVOLVE_SRC_BEFORE"
  not_symlink "$EVOLVE_SRC_AFTER" && [ -d "$EVOLVE_SRC_AFTER" ] || die "invalid EVOLVE_SRC_AFTER"
  src_before="$(cd -- "$EVOLVE_SRC_BEFORE" && pwd)"
  src_after="$(cd -- "$EVOLVE_SRC_AFTER" && pwd)"
  manifest_file="${EVOLVE_MANIFEST_FILE:-}"
  if [ -n "$manifest_file" ]; then
    not_symlink "$manifest_file" && [ -f "$manifest_file" ] || die "invalid EVOLVE_MANIFEST_FILE"
  fi
else
  src_before="$auth_work/src-before"
  src_after="$auth_work/src-after"
  mkdir -m 0700 -- "$src_before" "$src_after"
  git_io_export_tree "$repo_root" "$base_arg" "$src_before"
  cp -a -- "$src_before/." "$src_after/"
  git_io_export_tree "$repo_root" "$head_arg" "$src_after" "library/implementations/$key_arg"
  manifest_file=""
  if [ -e "$src_after/library/implementations/$key_arg/manifest.json" ]; then
    manifest_file="$auth_work/manifest.json"
    mv -- "$src_after/library/implementations/$key_arg/manifest.json" "$manifest_file"
  fi
fi

check_tree "$src_before/framework" "$src_after/library/implementations/$key_arg"
[ ! -e "$src_after/library/implementations/$key_arg/manifest.json" ] || die "manifest.json present in staged linker input"

policy_file="$src_before/framework/ci/policy.json"
not_symlink "$policy_file" && [ -f "$policy_file" ] || die "missing protected policy.json"

select_args=(select-workload --policy "$policy_file")
if [ -n "$manifest_file" ]; then
  select_args+=(--manifest "$manifest_file")
fi
wl_json="$(node "$helper_js" "${select_args[@]}")"
workload_id="$(jq -r '.workload' <<< "$wl_json")"
caller_root="$(jq -r '.caller // empty' <<< "$wl_json")"
base_crate="$(jq -r '.base_crate' <<< "$wl_json")"
declared_target="$(jq -r '.declared_target' <<< "$wl_json")"
assumptions_json="$(jq -c '.assumptions' <<< "$wl_json")"
law_module="$(jq -r '.law_module' <<< "$wl_json")"
law_symbol="$(jq -r '.law_symbol' <<< "$wl_json")"
contract_surface_json="$(jq -c '.contract_surface' <<< "$wl_json")"
entry_signature="$(jq -r '.entry_signature' <<< "$wl_json")"
generator_rel="$(jq -r '.generator' <<< "$wl_json")"
policy_sha="$(jq -r '.policy_sha256' <<< "$wl_json")"
manifest_sha_json="$(jq -c '.manifest_sha256' <<< "$wl_json")"
objective_caller="$(jq -r '.objective_caller' <<< "$wl_json")"

[ "$declared_target" = "x86_64-linux" ] || die "unsupported declared target in policy: $declared_target"

check_tree "$before_dir" "$after_dir"
for d in "$before_dir" "$after_dir"; do
  not_symlink "$d/evolve" && [ -f "$d/evolve" ] && [ -s "$d/evolve" ] && [ -x "$d/evolve" ] || die "invalid evolve executable in $d"
  for f in source-hashes.txt proof-hashes.txt build-commands.txt; do
    not_symlink "$d/$f" && [ -f "$d/$f" ] && [ -s "$d/$f" ] || die "missing or empty $f in $d"
  done
done

before_evolve_sha="$(sha256sum -- "$before_dir/evolve" | awk '{print $1}')"
after_evolve_sha="$(sha256sum -- "$after_dir/evolve" | awk '{print $1}')"
[ "$before_evolve_sha" != "$after_evolve_sha" ] || die "before and after artifact digests must be distinct"

cand_dir="$src_after/library/implementations/$key_arg"
[ -d "$cand_dir" ] || die "missing staged candidate directory"
if [ -f "$cand_dir/src/lib.rt" ]; then
  cand_mode="crate"
else
  cand_mode="delta"
fi

(
  cd -- "$cand_dir"
  find . -type f -print0 | sed -z 's|^\./||' | LC_ALL=C sort -z | xargs -0 -r sha256sum
) > "$auth_work/submitted-files.txt"
[ -s "$auth_work/submitted-files.txt" ] || die "no submitted files found"

before_stage="$auth_work/expected-before"
stage_expected_before "$src_before" "$before_stage" "$caller_root" "$base_crate" "$law_module" "$tar_file"
(
  cd -- "$before_stage"
  find "$base_crate" connector cli entry -type f \( -name '*.rt' -o -name '*.rs' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
) > "$auth_work/expected-before.txt"
[ -s "$auth_work/expected-before.txt" ] || die "failed to stage expected baseline sources"

verify_src_args=(
  verify-sources
  --before-hashes "$before_dir/source-hashes.txt"
  --after-hashes "$after_dir/source-hashes.txt"
  --submitted-hashes "$auth_work/submitted-files.txt"
  --expected-before-hashes "$auth_work/expected-before.txt"
  --mode "$cand_mode"
  --base-crate "$base_crate"
)
if [ "$cand_mode" = "crate" ]; then
  conn_stage="$auth_work/expected-connector"
  mkdir -p "$conn_stage/connector/src" "$conn_stage/connector/proofs"
  cp -a -- "$src_before/framework/connector/candidate/proofs/." "$conn_stage/connector/proofs/"
  if [ "$law_module" = "Rattle.cell.specs.SessionBody" ]; then
    cp -a -- "$src_before/framework/connector/candidate/src/." "$conn_stage/connector/src/"
  else
    render_protected_file "$src_before/framework/connector/candidate/src/lib.rt" "$conn_stage/connector/src/lib.rt" "$law_module"
  fi
  (
    cd -- "$conn_stage"
    find connector -type f \( -name '*.rt' -o -name '*.rs' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
  ) > "$auth_work/expected-connector.txt"
  verify_src_args+=(--connector-hashes "$auth_work/expected-connector.txt")
fi
source_json="$(node "$helper_js" "${verify_src_args[@]}")"

before_proof_json="$(node "$helper_js" verify-proofs --file "$before_dir/proof-hashes.txt" --evolve-sha "$before_evolve_sha" --mode before --base-crate "$base_crate")"
after_proof_json="$(node "$helper_js" verify-proofs --file "$after_dir/proof-hashes.txt" --evolve-sha "$after_evolve_sha" --mode after --base-crate "$base_crate" --candidate-mode "$cand_mode")"

before_build_json="$(node "$helper_js" verify-build-log --file "$before_dir/build-commands.txt" --sdk-dir "$sdk_dir" --mode before --base-crate "$base_crate")"
after_build_json="$(node "$helper_js" verify-build-log --file "$after_dir/build-commands.txt" --sdk-dir "$sdk_dir" --mode after --base-crate "$base_crate" --candidate-mode "$cand_mode")"

mapfile -t law_paths < <(jq -r '.law_paths[]' <<< "$wl_json")
[ "${#law_paths[@]}" -gt 0 ] || die "empty law_paths"
for lp in "${law_paths[@]}"; do
  check_rel_no_symlinks "$src_before" "$lp"
  [ -e "$src_before/$lp" ] || die "missing protected law path: $lp"
  check_tree "$src_before/$lp"
done
(
  cd -- "$src_before"
  find "${law_paths[@]}" -type f \( -name '*.antt' -o -name '*.rt' \) -print0 | LC_ALL=C sort -zu | xargs -0 -r sha256sum
) > "$auth_work/law-files.txt"
[ -s "$auth_work/law-files.txt" ] || die "empty law files"
law_sha="$(sha256sum -- "$auth_work/law-files.txt" | awk '{print $1}')"
law_paths_json="$(jq -c '.law_paths' <<< "$wl_json")"

mapfile -t contract_surface_paths < <(jq -r '.contract_surface[]' <<< "$wl_json")
for sp in "${contract_surface_paths[@]}"; do
  check_rel_no_symlinks "$src_before" "$sp"
  [ -f "$src_before/$sp" ] || die "missing protected contract surface file: $sp"
done

contract_rt="$src_before/framework/connector/candidate/src/lib.rt"
if [ -n "$caller_root" ]; then
  contract_rt="$src_before/$caller_root/src/lib.rt"
fi
not_symlink "$contract_rt" && [ -f "$contract_rt" ] || die "missing caller contract: $contract_rt"

generator_path="$src_before/$generator_rel"
check_rel_no_symlinks "$src_before" "$generator_rel"
[ -f "$generator_path" ] || die "missing generator: $generator_rel"
generator_sha="$(sha256sum -- "$generator_path" | awk '{print $1}')"

remaining_seconds >/dev/null
node "$sandbox_js" check
workload_bin="$auth_work/workload.bin"
workload_meta="$auth_work/workload-meta.json"
t0="$(date +%s%3N)"
node "$generator_path" --out "$workload_bin" --meta-out "$workload_meta" >/dev/null
printf 'equivalence_workload_generation\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"
eq_input_sha="$(sha256sum -- "$workload_bin" | awk '{print $1}')"
eq_input_bytes="$(wc -c < "$workload_bin" | tr -d '[:space:]')"

run_isolated_binary() {
  local bin_path="$1" expected_sha="$2" in_path="$3" out_path="$4" err_path="$5" label="$6"
  local rem step_to
  rem="$(remaining_seconds)"
  step_to=$((rem < 10 ? rem : 10))
  timeout --signal=TERM --kill-after=1s "$((step_to + 2))" node "$sandbox_js" run \
    --binary "$bin_path" \
    --expected-sha256 "$expected_sha" \
    --input "$in_path" \
    --stdout "$out_path" \
    --stderr "$err_path" \
    --timeout "$step_to" \
    --label "$label"
}

t0="$(date +%s%3N)"
run_isolated_binary "$before_dir/evolve" "$before_evolve_sha" "$workload_bin" "$auth_work/before.out" "$auth_work/before.err" "equivalence-baseline"
printf 'equivalence_baseline_run\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"
t0="$(date +%s%3N)"
run_isolated_binary "$after_dir/evolve" "$after_evolve_sha" "$workload_bin" "$auth_work/after.out" "$auth_work/after.err" "equivalence-candidate"
printf 'equivalence_candidate_run\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"
[ -s "$auth_work/before.out" ] || die "empty baseline output on protected workload"
cmp -s -- "$auth_work/before.out" "$auth_work/after.out" || die "baseline and candidate outputs differ on protected workload"

recalc_result_sha="$(sha256sum -- "$auth_work/before.out" | awk '{print $1}')"
recalc_result_bytes="$(wc -c < "$auth_work/before.out" | tr -d '[:space:]')"
eq_base_err_bytes="$(wc -c < "$auth_work/before.err" | tr -d '[:space:]')"
eq_cand_err_bytes="$(wc -c < "$auth_work/after.err" | tr -d '[:space:]')"

expected_out_sha="$(jq -r '.expected_output_sha256 // empty' "$workload_meta")"
expected_out_bytes="$(jq -r '.expected_output_bytes // empty' "$workload_meta")"
if [ -n "$expected_out_sha" ]; then
  [ "$recalc_result_sha" = "$expected_out_sha" ] || die "actual output SHA256 does not match expected legal workload output"
fi
if [ -n "$expected_out_bytes" ]; then
  [ "$recalc_result_bytes" = "$expected_out_bytes" ] || die "actual output size does not match expected legal workload output"
fi

wire_input="$auth_work/wire-input.bin"
measurement_json="$(node "$helper_js" verify-measurement \
  --measurement "$meas_file" \
  --workload-meta "$workload_meta" \
  --workload-id "$workload_id" \
  --declared-target "$declared_target" \
  --before-sha "$before_evolve_sha" \
  --after-sha "$after_evolve_sha" \
  --result-sha "$recalc_result_sha" \
  --result-bytes "$recalc_result_bytes" \
  --wire-out "$wire_input")"

rem="$(remaining_seconds)"
obj_out="$auth_work/objective-out"
t0="$(date +%s%3N)"
(
  cd -- "$src_before"
  TMPDIR="$auth_work" timeout --signal=TERM --kill-after=5s "$rem" \
    bash "$src_before/framework/entry/build.sh" --caller "$objective_caller" "$sdk_dir" "$tar_file" "$obj_out"
)
printf 'objective_build\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"

not_symlink "$obj_out" && [ -d "$obj_out" ] || die "missing objective build output"
check_tree "$obj_out"
not_symlink "$obj_out/evolve" && [ -f "$obj_out/evolve" ] && [ -s "$obj_out/evolve" ] && [ -x "$obj_out/evolve" ] || die "invalid objective evolve executable"
for f in source-hashes.txt proof-hashes.txt build-commands.txt; do
  not_symlink "$obj_out/$f" && [ -f "$obj_out/$f" ] && [ -s "$obj_out/$f" ] || die "missing or empty $f in objective output"
done

obj_evolve_sha="$(sha256sum -- "$obj_out/evolve" | awk '{print $1}')"
(
  cd -- "$src_before/$objective_caller"
  find src specs proofs -type f \( -name '*.rt' -o -name '*.rs' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
) > "$auth_work/expected-obj-sources.txt"
obj_src_json="$(node "$helper_js" verify-objective-sources --file "$obj_out/source-hashes.txt" --expected "$auth_work/expected-obj-sources.txt")"
obj_proof_json="$(node "$helper_js" verify-proofs --file "$obj_out/proof-hashes.txt" --evolve-sha "$obj_evolve_sha" --mode objective --base-crate objective)"
obj_build_json="$(node "$helper_js" verify-build-log --file "$obj_out/build-commands.txt" --sdk-dir "$sdk_dir" --mode objective --base-crate objective)"

obj_wire_sha="$(sha256sum -- "$wire_input" | awk '{print $1}')"
obj_wire_bytes="$(wc -c < "$wire_input" | tr -d '[:space:]')"
t0="$(date +%s%3N)"
run_isolated_binary "$obj_out/evolve" "$obj_evolve_sha" "$wire_input" "$auth_work/objective.out" "$auth_work/objective.err" "objective"
node "$helper_js" check-objective-byte --file "$auth_work/objective.out"
printf 'objective_check\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"

remaining_seconds >/dev/null

caller_json="null"
if [ -n "$caller_root" ]; then
  caller_json="$(jq -Rn --arg c "$caller_root" '$c')"
fi

jq -n \
  --arg base "$base_arg" \
  --arg head "$head_arg" \
  --arg tree "$head_tree" \
  --arg base_tree "$base_tree" \
  --arg key "$key_arg" \
  --argjson deadline_epoch "$deadline_epoch" \
  --arg workload "$workload_id" \
  --argjson caller "$caller_json" \
  --arg base_crate "$base_crate" \
  --arg mode "$cand_mode" \
  --arg declared_target "$declared_target" \
  --argjson assumptions "$assumptions_json" \
  --arg law_module "$law_module" \
  --arg law_symbol "$law_symbol" \
  --argjson contract_surface "$contract_surface_json" \
  --arg entry_signature "$entry_signature" \
  --argjson law_paths "$law_paths_json" \
  --arg generator "$generator_rel" \
  --arg objective_caller "$objective_caller" \
  --argjson manifest_sha256 "$manifest_sha_json" \
  --arg policy_sha256 "$policy_sha" \
  --arg law_sha256 "$law_sha" \
  --arg generator_sha256 "$generator_sha" \
  --arg sdk_release_sha256 "$PIN_RELEASE_SHA" \
  --arg rattle_compiler_sha256 "$PIN_RATTLE_SHA" \
  --arg rattle_source_sha256 "$PIN_SRC_SHA" \
  --arg before_art "$before_evolve_sha" \
  --arg after_art "$after_evolve_sha" \
  --arg obj_art "$obj_evolve_sha" \
  --argjson src "$source_json" \
  --argjson obj_src "$obj_src_json" \
  --argjson before_proof "$before_proof_json" \
  --argjson after_proof "$after_proof_json" \
  --argjson obj_proof "$obj_proof_json" \
  --argjson before_build "$before_build_json" \
  --argjson after_build "$after_build_json" \
  --argjson obj_build "$obj_build_json" \
  --argjson measurement "$measurement_json" \
  '{
    base: $base,
    head: $head,
    tree: $tree,
    base_tree: $base_tree,
    key: $key,
    deadline_epoch: $deadline_epoch,
    policy_sha256: $policy_sha256,
    law_sha256: $law_sha256,
    law_paths: $law_paths,
    generator_sha256: $generator_sha256,
    target: {
      workload: $workload,
      caller: $caller,
      base_crate: $base_crate,
      mode: $mode,
      declared_target: $declared_target,
      assumptions: $assumptions,
      law_module: $law_module,
      law_symbol: $law_symbol,
      contract_surface: $contract_surface,
      entry_signature: $entry_signature,
      generator: $generator,
      objective_caller: $objective_caller,
      manifest_sha256: $manifest_sha256
    },
    toolchain: {
      sdk_release_sha256: $sdk_release_sha256,
      rattle_compiler_sha256: $rattle_compiler_sha256,
      rattle_source_sha256: $rattle_source_sha256
    },
    source: {
      before_sha256: $src.before_sha256,
      after_sha256: $src.after_sha256,
      objective_sha256: $obj_src.source_hashes_sha256,
      submitted_sha256: $src.submitted_sha256,
      submitted_files: $src.submitted_files
    },
    proof: {
      before_sha256: $before_proof.canonical_proof_sha256,
      after_sha256: $after_proof.canonical_proof_sha256,
      objective_sha256: $obj_proof.canonical_proof_sha256,
      before_verdict_sha256: $before_proof.verdict_sha256,
      after_verdict_sha256: $after_proof.verdict_sha256,
      objective_verdict_sha256: $obj_proof.verdict_sha256,
      before_theorems: $before_proof.theorems,
      after_theorems: $after_proof.theorems,
      objective_theorems: $obj_proof.theorems
    },
    build: {
      before_commands_sha256: $before_build.commands_sha256,
      after_commands_sha256: $after_build.commands_sha256,
      objective_commands_sha256: $obj_build.commands_sha256,
      before_artifact_sha256: $before_art,
      after_artifact_sha256: $after_art,
      objective_artifact_sha256: $obj_art
    },
    measurement: $measurement
  }' > "$auth_work/receipt-input.json"

t0="$(date +%s%3N)"
atomic_install "$receipt_parent_abs" receipt "$receipt_abs" "receipt" node "$helper_js" write-receipt --input "$auth_work/receipt-input.json"
printf 'receipt_written\t%s\t%s\n' "$t0" "$(date +%s%3N)" >> "$auth_stages"

if [ -n "${EVOLVE_OBSERVATION_OUT:-}" ]; then
  for p in "$obs_js" "${EVOLVE_SUBJECT_FILE:-}" "${EVOLVE_GATE_STAGES_FILE:-}" "${EVOLVE_BENCH_OBS_FILE:-}"; do
    [ -n "$p" ] && not_symlink "$p" && [ -f "$p" ] || die "missing observation input: $p"
  done
  resolve_out_file "$EVOLVE_OBSERVATION_OUT" "EVOLVE_OBSERVATION_OUT" obs_parent_abs obs_abs
  jq -nc \
    --arg eis "$eq_input_sha" --argjson eib "$eq_input_bytes" --arg eos "$recalc_result_sha" --argjson eob "$recalc_result_bytes" \
    --argjson ebb "$eq_base_err_bytes" --argjson ecb "$eq_cand_err_bytes" --arg exs "$expected_out_sha" --arg exb "$expected_out_bytes" \
    --arg oart "$obj_evolve_sha" --arg ows "$obj_wire_sha" --argjson owb "$obj_wire_bytes" \
    '{equivalence:{input_sha256:$eis,input_bytes:$eib,outputs_identical:true,output_sha256:$eos,output_bytes:$eob,baseline_stderr_bytes:$ebb,candidate_stderr_bytes:$ecb,expected_output_sha256:(if $exs=="" then null else $exs end),expected_output_bytes:(if $exb=="" then null else ($exb|tonumber) end)},objective:{artifact_sha256:$oart,wire_sha256:$ows,wire_bytes:$owb,output_byte:"01"}}' > "$auth_work/auth-meta.json"
  rem="$(remaining_seconds)"
  atomic_install "$obs_parent_abs" observation "$obs_abs" "observation sidecar" \
    timeout --signal=TERM --kill-after=5s "$rem" node "$obs_js" write-observation \
      --subject "$EVOLVE_SUBJECT_FILE" --gate-stages "$EVOLVE_GATE_STAGES_FILE" --bench-obs "$EVOLVE_BENCH_OBS_FILE" \
      --auth-stages "$auth_stages" --auth-meta "$auth_work/auth-meta.json" --receipt "$receipt_abs" --measurement "$meas_file"
  not_symlink "$obs_abs" && [ -f "$obs_abs" ] && [ -s "$obs_abs" ] || die "failed to write observation sidecar"
  remaining_seconds >/dev/null
node "$sandbox_js" check
fi
