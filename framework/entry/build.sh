set -euo pipefail

[ "$#" -eq 3 ] || { echo "usage: $0 SDK SOURCE_TAR NEW_OUT" >&2; exit 2; }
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

sdk_arg="$1"; tar_arg="$2"; out_arg="$3"; scratch_base="${TMPDIR:-/tmp}"
[ -n "$sdk_arg" ] && not_symlink "$sdk_arg" && [ -d "$sdk_arg" ] || die "invalid SDK directory"
[ -n "$tar_arg" ] && not_symlink "$tar_arg" && [ -f "$tar_arg" ] || die "invalid SOURCE_TAR file"
out_clean="$out_arg"
while [ "${#out_clean}" -gt 1 ] && [ "${out_clean%/}" != "$out_clean" ]; do out_clean="${out_clean%/}"; done
[ -n "$out_clean" ] && [ ! -L "$out_clean" ] && [ ! -e "$out_clean" ] || die "NEW_OUT already exists or is invalid"
[ -d "$(dirname -- "$out_clean")" ] || die "invalid NEW_OUT parent directory"
not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../.." && pwd)"
sdk_dir="$(cd -- "$sdk_arg" && pwd)"
tar_file="$(cd -- "$(dirname -- "$tar_arg")" && pwd)/$(basename -- "$tar_arg")"
[ ! -L "$sdk_dir/release.json" ] && [ -f "$sdk_dir/release.json" ] || die "missing release.json in SDK"
[ ! -L "$sdk_dir/rattle" ] && [ -f "$sdk_dir/rattle" ] && [ -x "$sdk_dir/rattle" ] || die "missing rattle compiler in SDK"

work="$(mktemp -d "$scratch_base/evolve-build.XXXXXX")"
cleanup() {
  rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

check_tree "$repo_root/framework/contracts/cell" "$repo_root/library" "$repo_root/framework/entry" "$sdk_dir"

(
  cd -- "$sdk_dir"
  printf '%s\n' \
    "1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec  release.json" \
    "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  rattle" | sha256sum -c --quiet
  jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
)
printf '4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0  %s\n' "$tar_file" | sha256sum -c --quiet

cli_member="rattle-3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/examples/zlib/cli"
cli_paths=("$cli_member/src" "$cli_member/specs" "$cli_member/proofs")
tar_list="$(tar -tvzf "$tar_file" "${cli_paths[@]}")"
[ -n "$tar_list" ] || die "missing cli members in archive"
while IFS= read -r line; do
  [[ "$line" == [-d]* ]] || die "disallowed archive entry: $line"
done <<< "$tar_list"

mkdir -p "$work/cell/"{src,specs,proofs} "$work/cli" "$work/entry/"{src,proofs} \
  "$work/bazel-out/k8-fastbuild/bin/"{cell,cli,entry}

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

assemble_cell_dir() {
  copy_layer "$repo_root/framework/contracts/cell/$1" "$work/cell/$1" "$2"
  copy_layer "$repo_root/library/$1" "$work/cell/$1" "$2"
}

assemble_cell_dir src lib.rt
{ head -n 1 "$repo_root/library/src/lib.rt"; cat "$repo_root/framework/contracts/cell/src/lib.rt"; tail -n +2 "$repo_root/library/src/lib.rt"; } > "$work/cell/src/lib.rt"
assemble_cell_dir specs Lib.antt
cat "$repo_root/framework/contracts/cell/specs/Lib.antt" "$repo_root/library/specs/Lib.antt" > "$work/cell/specs/Lib.antt"
assemble_cell_dir proofs Lib.antt
cp -- "$repo_root/library/proofs/Lib.antt" "$work/cell/proofs/Lib.antt"

tar -xzf "$tar_file" -C "$work/cli" --strip-components=5 "${cli_paths[@]}"
copy_layer "$repo_root/framework/entry/src" "$work/entry/src"
copy_layer "$repo_root/framework/entry/proofs" "$work/entry/proofs"
check_tree "$work"

(cd -- "$work" && find cell cli entry -type f \( -name '*.rt' -o -name '*.antt' \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$work/source-hashes.txt"
[ -s "$work/source-hashes.txt" ] || die "no source files hashed"

jq_array() {
  local -n _out="$1"
  local raw
  raw="$(jq -r --arg sdk "$sdk_dir" "$2" "$sdk_dir/release.json")"
  [ -n "$raw" ] || die "empty jq query result"
  mapfile -t _out <<< "$raw"
}

collect_antt() {
  local dir="$1" f
  local -n _out="$2"
  _out=()
  (cd -- "$work" && find "$dir" -maxdepth 1 -type f -name '*.antt' -print0 | LC_ALL=C sort -z) > "$work/.list"
  while IFS= read -r -d '' f; do _out+=(--antt "${f##*/}=$f"); done < "$work/.list"
  rm -f "$work/.list"
}

jq_array std_imports '.actions[0][7:11] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
jq_array std_codegen '.actions[0][11:15] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
jq_array theorem_common '.actions[1][7:-4] | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'

lib_crates="core,os,access,global,alloc,heap,std"
bin_root="bazel-out/k8-fastbuild/bin"

run_step() {
  local log="$work/step.log"
  { printf '%q' "$sdk_dir/rattle"; printf ' %q' "$@"; printf '\n'; } >> "$work/build-commands.txt"
  if ! (cd -- "$work" && "$sdk_dir/rattle" "$@") > "$log" 2>&1; then cat "$log" >&2; return 1; fi
  [ ! -s "$log" ] || { cat "$log" >&2; die "unexpected diagnostic in compiler output"; }
}

compile_lib() {
  local crate="$1" out="$bin_root/$1/$1" src="$1/src/lib.rt"
  local -a specs=() proofs=()
  collect_antt "$crate/specs" specs
  collect_antt "$crate/proofs" proofs
  run_step interface --crate-name "$crate" --threads 1 --output "$out.rti" "${std_imports[@]}" "$src"
  run_step bodies --crate-name "$crate" --threads 1 --output "$out.rtb" "${std_imports[@]}" "${std_codegen[@]}" --export-output "$out.rtg" "$src"
  run_step codegen-interface --crate-name "$crate" --threads 1 --output "$out.rtc" "${std_imports[@]}" "${std_codegen[@]}" "$src"
  run_step contracts --crate-name "$crate" --threads 1 --library-crates "$lib_crates" --output "$out.contracts" "${theorem_common[@]}" "${std_codegen[@]}" "${specs[@]}" "$src"
  run_step theorem --crate-name "$crate" --threads 12 --library-crates "$lib_crates" --output "$out.theorem" "${theorem_common[@]}" "${std_codegen[@]}" --contracts "$out.contracts" "${proofs[@]}" "$src"
}

compile_lib cell
compile_lib cli

entry_proofs=()
collect_antt entry/proofs entry_proofs
dep_ifaces=(--interface "$bin_root/cell/cell.rti" --interface "$bin_root/cli/cli.rti")
dep_codegen=(--codegen-interface "$bin_root/cell/cell.rtc" --codegen-interface "$bin_root/cli/cli.rtc")
dep_contracts=(--contracts "$bin_root/cell/cell.contracts" --contracts "$bin_root/cli/cli.contracts")
run_step bodies --crate-name entry --threads 1 --output "$bin_root/entry/entry.rtb" "${std_imports[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" --export-output "$bin_root/entry/entry.rtg" entry/src/main.rt
run_step theorem --crate-name entry --threads 12 --library-crates "$lib_crates" --output "$bin_root/entry/entry.theorem" "${theorem_common[@]}" "${dep_ifaces[@]}" "${std_codegen[@]}" "${dep_codegen[@]}" "${dep_contracts[@]}" "${entry_proofs[@]}" entry/src/main.rt

jq_array verdict_args '
  .actions[2] | reduce .[] as $i ([];
    if $i == "candidate" then . + ["entry"]
    elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.verdict" then . + ["bazel-out/k8-fastbuild/bin/entry/entry.verdict"]
    elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.rtb" then
      . + ["bazel-out/k8-fastbuild/bin/cell/cell.rtb", "--bodies", "bazel-out/k8-fastbuild/bin/cli/cli.rtb", "--bodies", "bazel-out/k8-fastbuild/bin/entry/entry.rtb"]
    elif $i == "bazel-out/k8-fastbuild/bin/candidate/candidate.theorem" then
      . + ["bazel-out/k8-fastbuild/bin/cell/cell.theorem", "bazel-out/k8-fastbuild/bin/cli/cli.theorem", "bazel-out/k8-fastbuild/bin/entry/entry.theorem"]
    else . + [$i] end
  ) | map(sub("^(?<p>([^=]*=)?)(?<q>bazel-out/k8-fastbuild/bin/external/|external/)"; "\(.p)\($sdk)/\(.q)"))[]'
run_step "${verdict_args[@]}"

verdict_bin="$work/$bin_root/entry/entry.verdict"
[ ! -L "$verdict_bin" ] && [ -f "$verdict_bin" ] && [ -s "$verdict_bin" ] && [ -x "$verdict_bin" ] || die "missing, empty, or nonexecutable verdict"
mkdir -m 0700 -- "$out_clean" || die "NEW_OUT already exists or cannot be created"
out_dir="$(cd -- "$out_clean" && pwd)"
cp -- "$work/source-hashes.txt" "$out_dir/source-hashes.txt"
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
