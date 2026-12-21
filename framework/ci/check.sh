#!/usr/bin/env bash
set -euo pipefail

[ "$#" -eq 3 ] || { echo "usage: $0 SDK TAR NEW_DIR" >&2; exit 2; }

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../.." && pwd)"
connector_lib="$repo_root/framework/connector/lib.sh"
[ ! -L "$connector_lib" ] && [ -f "$connector_lib" ] || { echo "missing framework/connector/lib.sh" >&2; exit 1; }
source "$connector_lib"

MAX_BUDGET_SECS=600
PIN_SRC_SHA="4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0"

unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GIT_ASKPASS SSH_ASKPASS AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN

now_epoch="$(date +%s)"
if [ "${EVOLVE_DEADLINE+set}" = set ]; then
  [[ "$EVOLVE_DEADLINE" =~ ^[0-9]+$ ]] && [ "$EVOLVE_DEADLINE" -gt 0 ] || die "invalid EVOLVE_DEADLINE: $EVOLVE_DEADLINE"
  effective_deadline="$EVOLVE_DEADLINE"
  [ "$((effective_deadline - now_epoch))" -le "$MAX_BUDGET_SECS" ] || effective_deadline=$((now_epoch + MAX_BUDGET_SECS))
else
  effective_deadline=$((now_epoch + MAX_BUDGET_SECS))
fi

remaining_budget() {
  local rem=$((effective_deadline - $(date +%s)))
  [ "$rem" -gt 0 ] || die "deadline exceeded"
  echo "$rem"
}

run_with_deadline() {
  timeout --signal=TERM --kill-after=5 "$(remaining_budget)" "$@"
}

sdk_arg="$1"; tar_arg="$2"; out_arg="$3"; scratch_base="${TMPDIR:-/tmp}"
[ -n "$sdk_arg" ] && not_symlink "$sdk_arg" && [ -d "$sdk_arg" ] || die "invalid SDK directory"
[ -n "$tar_arg" ] && not_symlink "$tar_arg" && [ -f "$tar_arg" ] || die "invalid TAR file"
not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

out_clean="$out_arg"
while [ "${#out_clean}" -gt 1 ] && [ "${out_clean%/}" != "$out_clean" ]; do out_clean="${out_clean%/}"; done
[ -n "$out_clean" ] && [ "$out_clean" != "/" ] && not_symlink "$out_clean" && [ ! -e "$out_clean" ] || die "NEW_DIR already exists or is invalid"
out_parent="$(dirname -- "$out_clean")"
not_symlink "$out_parent" && [ -d "$out_parent" ] || die "invalid NEW_DIR parent directory"

sdk_dir="$(cd -- "$sdk_arg" && pwd)"
tar_file="$(cd -- "$(dirname -- "$tar_arg")" && pwd)/$(basename -- "$tar_arg")"

verify_pinned_sdk
printf '%s  %s\n' "$PIN_SRC_SHA" "$tar_file" | sha256sum -c --quiet

for req_file in framework/ci/verify-syntax.sh framework/entry/build.sh framework/ci/receipt_io.mjs framework/ci/policy.json framework/ci/sandbox_exec.mjs framework/ci/verify-sandbox.mjs; do
  [ ! -L "$repo_root/$req_file" ] && [ -f "$repo_root/$req_file" ] || die "missing $req_file"
done
for req_dir in library framework/contracts/cell framework/objective framework/registry framework/authority; do
  not_symlink "$repo_root/$req_dir" && [ -d "$repo_root/$req_dir" ] || die "missing $req_dir"
done

(cd -- "$repo_root" && run_with_deadline bash "$repo_root/framework/ci/verify-syntax.sh")

caller_specs=("lookup:" "objective:framework/objective" "registry:framework/registry" "authority:framework/authority")
work="$(mktemp -d "$scratch_base/evolve-check.XXXXXX")"
created_out_dir=""
check_completed=0
declare -a active_pids=()

cleanup() {
  local pid
  for pid in "${active_pids[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  for pid in "${active_pids[@]:-}"; do wait "$pid" 2>/dev/null || true; done
  rm -rf -- "$work"
  [ "$check_completed" -ne 0 ] || [ -z "$created_out_dir" ] || rm -rf -- "$created_out_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -m 0700 -- "$out_clean" || die "cannot create NEW_DIR"
out_dir="$(cd -- "$out_clean" && pwd)"
created_out_dir="$out_dir"

detect_max_jobs() {
  local mem_kb cpus rem jobs=1
  mem_kb="$(awk '/^MemAvailable:/ { print $2; f=1; exit } END { if (!f) print 0 }' /proc/meminfo 2>/dev/null || echo 0)"
  [ "$mem_kb" -ne 0 ] || mem_kb="$(awk '/^MemFree:/ { print $2; f=1; exit } END { if (!f) print 0 }' /proc/meminfo 2>/dev/null || echo 0)"
  cpus="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)"
  [[ "$mem_kb" =~ ^[0-9]+$ ]] || mem_kb=0
  [[ "$cpus" =~ ^[0-9]+$ ]] || cpus=1
  [ "$mem_kb" -ge 6291456 ] && [ "$cpus" -ge 4 ] && jobs=2
  [ "$mem_kb" -ge 12582912 ] && [ "$cpus" -ge 8 ] && jobs=3
  rem="$(remaining_budget)"
  [ "$rem" -lt 15 ] && jobs=1
  echo "$jobs"
}

max_jobs="$(detect_max_jobs)"
total_callers="${#caller_specs[@]}"
idx=0

while [ "$idx" -lt "$total_callers" ]; do
  remaining_budget >/dev/null
  declare -a batch_pids=() batch_names=()
  slot=0
  while [ "$slot" -lt "$max_jobs" ] && [ "$idx" -lt "$total_callers" ]; do
    spec="${caller_specs[$idx]}"
    name="${spec%%:*}"
    caller_rel="${spec#*:}"
    job_tmp="$work/tmp-$name"
    mkdir -m 0700 -- "$job_tmp"
    rem="$(remaining_budget)"
    (
      cd -- "$repo_root"
      args=("$sdk_dir" "$tar_file" "$out_dir/$name")
      [ -z "$caller_rel" ] || args=(--caller "$caller_rel" "${args[@]}")
      TMPDIR="$job_tmp" timeout --signal=TERM --kill-after=5 "$rem" bash "$repo_root/framework/entry/build.sh" "${args[@]}"
    ) > "$work/$name.log" 2>&1 &
    pid=$!
    batch_pids+=("$pid"); batch_names+=("$name"); active_pids+=("$pid"); idx=$((idx + 1)); slot=$((slot + 1))
  done
  for i in "${!batch_pids[@]}"; do
    wait "${batch_pids[$i]}" || { cat "$work/${batch_names[$i]}.log" >&2 || true; die "caller verification build failed: ${batch_names[$i]}"; }
  done
  active_pids=()
done

verify_hash_manifest_format() {
  local manifest="$1" label="$2" line path
  [ ! -L "$manifest" ] && [ -f "$manifest" ] && [ -s "$manifest" ] || die "missing or empty $label"
  while IFS= read -r line; do
    [[ "$line" =~ ^([0-9a-f]{64})\ \ (.+)$ ]] || die "malformed hash line in $label: $line"
    path="${BASH_REMATCH[2]}"
    [[ "$path" != /* ]] && [[ "$path" != *..* ]] || die "invalid path in $label: $path"
  done < "$manifest"
}

lookup_manifest_hash() { awk -v t="$2" '$2 == t && NF == 2 { print $1; exit }' "$1"; }

auth_pin="fe6461a3fae25f5b6e7ef90d1e16ccb6259b8b4ffae61f7aeb3a68fde94d65de"
sdk_rattle_q="$(printf '%q' "$sdk_dir/rattle")"

verify_caller_output() {
  local name="$1" caller_rel="$2" caller_out="$out_dir/$1"
  local src_hashes="$caller_out/source-hashes.txt" prf_hashes="$caller_out/proof-hashes.txt"
  local build_cmds="$caller_out/build-commands.txt" exe_path="$caller_out/evolve"
  local base_crate="cell" verdict_sha exe_sha stage_dir crate ext pat

  not_symlink "$caller_out" && [ -d "$caller_out" ] || die "missing caller output directory: $caller_out"
  verify_hash_manifest_format "$src_hashes" "$name/source-hashes.txt"
  verify_hash_manifest_format "$prf_hashes" "$name/proof-hashes.txt"
  [ ! -L "$build_cmds" ] && [ -f "$build_cmds" ] && [ -s "$build_cmds" ] || die "missing or empty $name/build-commands.txt"
  [ ! -L "$exe_path" ] && [ -f "$exe_path" ] && [ -s "$exe_path" ] && [ -x "$exe_path" ] || die "missing or invalid executable: $exe_path"
  ! grep -q '  candidate/' "$src_hashes" || die "unexpected candidate source in bootstrap build: $name"

  [ -z "$caller_rel" ] || base_crate="$(basename -- "$caller_rel")"
  stage_dir="$work/stage-$name"
  mkdir -m 0700 -- "$stage_dir"
  (
    work="$stage_dir"; load_sdk_flags
    if [ -z "$caller_rel" ]; then prepare_connector_workspace; else prepare_caller_workspace "$repo_root/$caller_rel"; fi
    install_entry_crate "$connector_law_mod"
    (cd -- "$work" && find "${connector_crates[@]}" entry -type f \( -name '*.rt' -o -name '*.rs' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$work/expected.hashes"
  )
  grep -v -E '^[0-9a-f]{64}  cli/' "$src_hashes" | LC_ALL=C sort > "$stage_dir/actual.hashes"
  LC_ALL=C sort "$stage_dir/expected.hashes" > "$stage_dir/expected.sorted"
  cmp -s -- "$stage_dir/expected.sorted" "$stage_dir/actual.hashes" || die "source hash mismatch in $name"
  [ -n "$(lookup_manifest_hash "$src_hashes" "cli/src/lib.rt")" ] || die "missing cli/src/lib.rt hash in $name"
  [ -n "$(lookup_manifest_hash "$src_hashes" "cli/proofs/Lib.antt")" ] || die "missing cli/proofs/Lib.antt hash in $name"

  awk -v p="$sdk_rattle_q " 'index($0, p) != 1 { exit 1 }' "$build_cmds" || die "unexpected compiler invocation in $name/build-commands.txt"
  for crate in "$base_crate" connector cli entry; do
    grep -Fq "theorem --crate-name $crate " "$build_cmds" || die "missing $crate theorem build step in $name"
  done
  for pat in "verdict " "--whole-program --no-fallback" "bazel-out/k8-fastbuild/bin/entry/entry.theorem" "bazel-out/k8-fastbuild/bin/entry/entry.verdict"; do
    grep -Fq -- "$pat" "$build_cmds" || die "missing verdict flag/artifact ($pat) in $name"
  done

  for crate in "$base_crate" connector cli; do
    for ext in rti rtb rtc contracts theorem; do
      [ -n "$(lookup_manifest_hash "$prf_hashes" "$crate/$crate.$ext")" ] || die "missing $crate/$crate.$ext digest in $name/proof-hashes.txt"
    done
  done
  for ext in rtb theorem verdict; do
    [ -n "$(lookup_manifest_hash "$prf_hashes" "entry/entry.$ext")" ] || die "missing entry/entry.$ext digest in $name/proof-hashes.txt"
  done

  verdict_sha="$(lookup_manifest_hash "$prf_hashes" "entry/entry.verdict")"
  exe_sha="$(sha256sum -- "$exe_path" | awk '{ print $1 }')"
  [ "$exe_sha" = "$verdict_sha" ] || die "installed executable digest mismatch for $name ($exe_sha != $verdict_sha)"
  [ "$name" != "authority" ] || [ "$exe_sha" = "$auth_pin" ] || die "authority executable digest mismatch ($exe_sha != $auth_pin)"
  if [ "$name" = "registry" ]; then
    node "$repo_root/framework/ci/receipt_io.mjs" write-identity \
      --policy "$repo_root/framework/ci/policy.json" \
      --caller "$caller_rel" \
      --repo-root "$repo_root" \
      --out "$caller_out/identity.json"
    [ ! -L "$caller_out/identity.json" ] && [ -f "$caller_out/identity.json" ] && [ -s "$caller_out/identity.json" ] || die "missing or empty $name/identity.json"
  fi
}

for spec in "${caller_specs[@]}"; do
  verify_caller_output "${spec%%:*}" "${spec#*:}"
done

if [ "${GITHUB_ACTIONS:-}" = "true" ] || [ "${CI:-}" = "true" ] || [ "${EVOLVE_VERIFY_SANDBOX:-}" = "1" ]; then
  mkdir -m 0700 -- "$work/sandbox"
  sandbox_args=(
    --sandbox-exec "$repo_root/framework/ci/sandbox_exec.mjs"
    --out-dir "$out_dir"
    --auth-pin "$auth_pin"
    --work-dir "$work/sandbox"
    --deadline "$effective_deadline"
  )
  bwrap_bin=""
  if [ "${EVOLVE_BWRAP_BIN+set}" = set ]; then
    bwrap_bin="$EVOLVE_BWRAP_BIN"
  else
    sdk_parent="$(cd -- "$(dirname -- "$sdk_dir")" && pwd -P)"
    if [ -e "$sdk_parent/bwrap" ] || [ -L "$sdk_parent/bwrap" ]; then
      bwrap_bin="$sdk_parent/bwrap"
    fi
  fi
  if [ -n "$bwrap_bin" ] || [ "${EVOLVE_BWRAP_BIN+set}" = set ]; then
    [[ "$bwrap_bin" == /* ]] && not_symlink "$bwrap_bin" && [ -f "$bwrap_bin" ] && [ -x "$bwrap_bin" ] || die "invalid bwrap helper"
    sandbox_args+=(--bwrap "$bwrap_bin")
  fi
  run_with_deadline node "$repo_root/framework/ci/verify-sandbox.mjs" "${sandbox_args[@]}" >/dev/null
fi

remaining_budget >/dev/null
check_completed=1
