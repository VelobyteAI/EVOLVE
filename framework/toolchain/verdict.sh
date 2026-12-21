set -euo pipefail
root="$PWD"
work="$1"
sdk_dir="$EVOLVE_SDK_DIR"
source "$root/framework/toolchain/sdk.sh"

verify_pinned_sdk
load_sdk_flags
mkdir -p "$work/$bin_root/cli" "$work/$bin_root/entry"
mkdir -p "$work/cli-stage"
cp -r "$EVOLVE_SOURCE"/rattle/examples/zlib/cli/{src,proofs,specs} "$work/cli-stage/"
(cd "$work/cli-stage" && sha256sum -c --quiet "$root/framework/toolchain/cli.sha256")
mv "$work/cli-stage" "$work/cli"
compile_lib cli
dep="$bin_root/cli/cli"
out="$bin_root/entry/entry"
collect_crate_specs entry specs
collect_crate_proofs entry proofs
specs=("${specs[@]/#--antt/--spec}")
args=(--crate-name entry --threads 6)
deps=("${std_imports[@]}" --interface "$dep.rti" "${std_codegen[@]}" --codegen-interface "$dep.rtc")
run_step bodies "${args[@]}" --output "$out.rtb" "${deps[@]}" --export-output "$out.rtg" entry/src/main.rt
run_step theorem "${args[@]}" --library-crates "$lib_crates" --output "$out.theorem" \
    "${theorem_common[@]}" --interface "$dep.rti" "${std_codegen[@]}" --codegen-interface "$dep.rtc" \
    --contracts "$dep.contracts" "${specs[@]}" "${proofs[@]}" entry/src/main.rt
run_verdict entry cli entry
write_proof_hashes "$work/proofs.sha256" cli entry
mkdir -p "$work/evidence/cli" "$work/evidence/entry"
cp "$work/$bin_root"/cli/cli.{rti,rtc,contracts,rtb,theorem,rtg} "$work/evidence/cli/"
cp "$work/$bin_root"/entry/entry.{rtb,theorem,rtg} "$work/evidence/entry/"
cp "$work/$out.verdict" "$work/program"
test -s "$work/program" && test -x "$work/program"
