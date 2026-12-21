set -euo pipefail

usage() {
  echo "usage: $0 [--caller CALLER_DIR [--candidate CAND_DIR]] SDK SOURCE_TAR NEW_OUT [KEY]" >&2
  exit 2
}

caller_arg=""
cand_arg=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --caller)
      [ "$#" -ge 2 ] || usage
      [ -z "$caller_arg" ] || usage
      caller_arg="$2"
      shift 2
      ;;
    --candidate)
      [ "$#" -ge 2 ] || usage
      [ -z "$cand_arg" ] || usage
      cand_arg="$2"
      shift 2
      ;;
    --)
      shift
      break
      ;;
    --*)
      usage
      ;;
    *)
      break
      ;;
  esac
done

[ "$#" -eq 3 ] || [ "$#" -eq 4 ] || usage

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../.." && pwd)"
connector_lib="$repo_root/framework/connector/lib.sh"
[ ! -L "$connector_lib" ] && [ -f "$connector_lib" ] || { echo "missing framework/connector/lib.sh" >&2; exit 1; }
source "$connector_lib"

sdk_arg="$1"; tar_arg="$2"; out_arg="$3"; key_arg="${4:-}"; scratch_base="${TMPDIR:-/tmp}"
[ -n "$sdk_arg" ] && not_symlink "$sdk_arg" && [ -d "$sdk_arg" ] || die "invalid SDK directory"
[ -n "$tar_arg" ] && not_symlink "$tar_arg" && [ -f "$tar_arg" ] || die "invalid SOURCE_TAR file"
if [ "$#" -eq 4 ] && [ -z "$key_arg" ]; then
  die "invalid implementation KEY: empty"
fi
if [ -n "$cand_arg" ] && [ -z "$caller_arg" ]; then
  die "--candidate requires --caller"
fi
if [ -n "$cand_arg" ] && [ -n "$key_arg" ]; then
  die "cannot combine --candidate and KEY"
fi

out_clean="$out_arg"
while [ "${#out_clean}" -gt 1 ] && [ "${out_clean%/}" != "$out_clean" ]; do out_clean="${out_clean%/}"; done
[ -n "$out_clean" ] && [ ! -L "$out_clean" ] && [ ! -e "$out_clean" ] || die "NEW_OUT already exists or is invalid"
[ -d "$(dirname -- "$out_clean")" ] || die "invalid NEW_OUT parent directory"
not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

sdk_dir="$(cd -- "$sdk_arg" && pwd)"
tar_file="$(cd -- "$(dirname -- "$tar_arg")" && pwd)/$(basename -- "$tar_arg")"

caller_dir=""
cand_dir=""
if [ -n "$caller_arg" ]; then
  not_symlink "$caller_arg" && [ -d "$caller_arg" ] || die "invalid CALLER_DIR directory"
  caller_dir="$(cd -- "$caller_arg" && pwd)"
  if [ -n "$key_arg" ]; then
    validate_key_name "$key_arg"
    not_symlink "$caller_dir/implementations" && [ -d "$caller_dir/implementations" ] || die "missing implementations directory in caller crate"
    cand_dir="$caller_dir/implementations/$key_arg"
  elif [ -n "$cand_arg" ]; then
    not_symlink "$cand_arg" && [ -d "$cand_arg" ] || die "invalid CAND_DIR directory"
    cand_dir="$(cd -- "$cand_arg" && pwd)"
  fi
fi

work="$(mktemp -d "$scratch_base/evolve-build.XXXXXX")"
cleanup() {
  rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

not_symlink "$repo_root/framework/entry" && [ -d "$repo_root/framework/entry" ] || die "invalid framework/entry directory"
check_tree "$repo_root/framework/entry"

verify_pinned_sdk
load_sdk_flags

printf '4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0  %s\n' "$tar_file" | sha256sum -c --quiet

cli_member="rattle-3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/cli"
cli_paths=("$cli_member/src" "$cli_member/specs" "$cli_member/proofs")
tar_list="$(tar -tvzf "$tar_file" "${cli_paths[@]}")"
[ -n "$tar_list" ] || die "missing cli members in archive"
while IFS= read -r line; do
  [[ "$line" == [-d]* ]] || die "disallowed archive entry: $line"
done <<< "$tar_list"

if [ -n "$caller_dir" ]; then
  prepare_caller_workspace "$caller_dir" "$cand_dir"
else
  prepare_connector_workspace "$key_arg"
fi

mkdir -p "$work/cli" "$work/$bin_root/cli"
tar -xzf "$tar_file" -C "$work/cli" --strip-components=5 "${cli_paths[@]}"
install_entry_crate "$connector_law_mod"
check_tree "$work"

(cd -- "$work" && find "${connector_crates[@]}" cli entry -type f \( -name '*.rt' -o -name '*.rs' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$work/source-hashes.txt"
[ -s "$work/source-hashes.txt" ] || die "no source files hashed"

compile_connector_stack
compile_lib cli

entry_proofs=()
collect_crate_proofs entry entry_proofs
dep_ifaces=("${connector_dep_ifaces[@]}" --interface "$bin_root/cli/cli.rti")
dep_codegen=("${connector_dep_codegen[@]}" --codegen-interface "$bin_root/cli/cli.rtc")
dep_contracts=("${connector_dep_contracts[@]}" --contracts "$bin_root/cli/cli.contracts")
run_step bodies --crate-name entry --threads 1 --output "$bin_root/entry/entry.rtb" "${std_imports[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" --export-output "$bin_root/entry/entry.rtg" entry/src/main.rt
run_step theorem --crate-name entry --threads 12 --library-crates "$lib_crates" --output "$bin_root/entry/entry.theorem" "${theorem_common[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "${dep_contracts[@]}" "${entry_proofs[@]}" entry/src/main.rt

run_verdict entry "${connector_crates[@]}" cli entry
write_proof_hashes "$work/proof-hashes.txt" "${connector_crates[@]}" cli entry

verdict_bin="$work/$bin_root/entry/entry.verdict"
[ ! -L "$verdict_bin" ] && [ -f "$verdict_bin" ] && [ -s "$verdict_bin" ] && [ -x "$verdict_bin" ] || die "missing, empty, or nonexecutable verdict"
mkdir -m 0700 -- "$out_clean" || die "NEW_OUT already exists or cannot be created"
out_dir="$(cd -- "$out_clean" && pwd)"
cp -- "$work/source-hashes.txt" "$out_dir/source-hashes.txt"
cp -- "$work/proof-hashes.txt" "$out_dir/proof-hashes.txt"
cp -- "$work/build-commands.txt" "$out_dir/build-commands.txt"
out_tmp="$(mktemp "$out_dir/.evolve.XXXXXX")"
if ! cp -- "$verdict_bin" "$out_tmp" || ! chmod 0755 "$out_tmp" || [ ! -s "$out_tmp" ] || [ ! -x "$out_tmp" ]; then
  rm -f -- "$out_tmp"
  die "staged executable invalid"
fi
if ! ln -- "$out_tmp" "$out_dir/evolve"; then
  rm -f -- "$out_tmp"
  die "failed to install $out_dir/evolve"
fi
rm -f -- "$out_tmp"
[ ! -L "$out_dir/evolve" ] && [ -f "$out_dir/evolve" ] && [ -s "$out_dir/evolve" ] && [ -x "$out_dir/evolve" ] && cmp -s -- "$verdict_bin" "$out_dir/evolve" || die "installed executable verification failed"
