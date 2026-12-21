#!/usr/bin/env bash
set -euo pipefail

unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GIT_ASKPASS SSH_ASKPASS AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../.." && pwd)"
bench_tmp="${BENCH_TMP:-${TMPDIR:-/tmp}}"
policy_file="${POLICY_FILE:-$repo_root/framework/ci/policy.json}"
workload_id="${WORKLOAD_ID:-}"
deadline_secs="${DEADLINE_SECS:-}"
bench_obs_out="${BENCH_OBS_OUT:-}"

pos=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --workload)
      [ "$#" -ge 2 ] || { echo "--workload requires a value" >&2; exit 2; }
      workload_id="$2"
      shift 2
      ;;
    --policy)
      [ "$#" -ge 2 ] || { echo "--policy requires a value" >&2; exit 2; }
      policy_file="$2"
      shift 2
      ;;
    --deadline)
      [ "$#" -ge 2 ] || { echo "--deadline requires a value" >&2; exit 2; }
      deadline_secs="$2"
      shift 2
      ;;
    --observation-out)
      [ "$#" -ge 2 ] || { echo "--observation-out requires a value" >&2; exit 2; }
      bench_obs_out="$2"
      shift 2
      ;;
    --)
      shift
      while [ "$#" -gt 0 ]; do pos+=("$1"); shift; done
      ;;
    -*)
      echo "unknown option: $1" >&2
      exit 2
      ;;
    *)
      pos+=("$1")
      shift
      ;;
  esac
done

baseline="${BASELINE:-${pos[0]:-}}"
candidate="${CANDIDATE:-${pos[1]:-$baseline}}"

[ -n "$baseline" ] || { echo "BASELINE or \$1 required" >&2; exit 2; }
[ -d "$bench_tmp" ] || { echo "invalid BENCH_TMP/TMPDIR: $bench_tmp" >&2; exit 2; }
[ ! -L "$policy_file" ] && [ -f "$policy_file" ] || { echo "missing policy file: $policy_file" >&2; exit 1; }
[ ! -L "$repo_root/framework/ci/receipt_io.mjs" ] && [ -f "$repo_root/framework/ci/receipt_io.mjs" ] || { echo "missing receipt_io.mjs" >&2; exit 1; }

select_args=(select-workload --policy "$policy_file")
if [ -n "$workload_id" ]; then
  select_args+=(--workload "$workload_id")
fi
wl_json="$(node "$repo_root/framework/ci/receipt_io.mjs" "${select_args[@]}")"
generator_rel="$(jq -r '.generator' <<< "$wl_json")"
resolved_wl="$(jq -r '.workload' <<< "$wl_json")"
generator_path="$repo_root/$generator_rel"
[ ! -L "$generator_path" ] && [ -f "$generator_path" ] || { echo "missing workload generator: $generator_path" >&2; exit 1; }

work="$(mktemp -d "$bench_tmp/evolve-paired.XXXXXX")"
cleanup() { rm -rf -- "$work"; }
trap cleanup EXIT

input_bin="$work/workload.bin"
meta_json="$work/workload-meta.json"
wl_gen_started_ms="$(date +%s%3N)"
node "$generator_path" --out "$input_bin" --meta-out "$meta_json" >/dev/null
wl_gen_finished_ms="$(date +%s%3N)"

extra_args=()
if [ -n "${OUT:-}" ]; then
  extra_args+=(--out "$OUT")
fi
if [ -n "$deadline_secs" ]; then
  extra_args+=(--deadline "$deadline_secs")
fi
if [ -n "$bench_obs_out" ]; then
  extra_args+=(--observation-out "$bench_obs_out" --workload-gen-started-ms "$wl_gen_started_ms" --workload-gen-finished-ms "$wl_gen_finished_ms")
fi

[ ! -L "$script_dir/measure.mjs" ] && [ -f "$script_dir/measure.mjs" ] || { echo "missing measure.mjs" >&2; exit 1; }

node "$script_dir/measure.mjs" \
  --baseline "$baseline" \
  --candidate "$candidate" \
  --input "$input_bin" \
  --workload-id "$resolved_wl" \
  --workload-meta "$meta_json" \
  --tmp-dir "$bench_tmp" \
  "${extra_args[@]}"
