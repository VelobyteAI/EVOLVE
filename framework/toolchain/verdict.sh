set -euo pipefail
root="$PWD"
work="$1"
sdk_dir="$EVOLVE_SDK_DIR"
source "$root/framework/toolchain/sdk.sh"

verify_pinned_sdk
load_sdk_flags
mkdir -p "$work/$bin_root"/{cli,evolve,entry}
mkdir -p "$work/cli"
cp -r "$EVOLVE_SOURCE"/rattle/examples/zlib/cli/{src,proofs,specs} "$work/cli/"
(cd "$work/cli" && sha256sum -c --quiet "$root/framework/toolchain/cli.sha256")
if [ "$#" -eq 1 ]; then
    if [ ! -d "$work/entry" ]; then
        mkdir -p "$work/entry"/{src,proofs}
        cp "$root/framework/toolchain/main.rt" "$work/entry/src/main.rt"
        cp "$root/framework/toolchain/Entry.antt" "$work/entry/proofs/Lib.antt"
    fi
    compile_lib cli
    compile_lib evolve
else
    cp -r "$2/evolve" "$work/evolve"
    cp -r "$2/evidence/cli" "$2/evidence/evolve" "$work/$bin_root/"
fi
dep="$bin_root/cli/cli"
lib="$bin_root/evolve/evolve"
out="$bin_root/entry/entry"
collect_crate_specs entry specs
collect_crate_proofs entry proofs
specs=("${specs[@]/#--antt/--spec}")
args=(--crate-name entry --threads 6)
deps=("${std_imports[@]}" --interface "$dep.rti" --interface "$lib.rti" "${std_codegen[@]}" --codegen-interface "$dep.rtc" --codegen-interface "$lib.rtc")
run_step bodies "${args[@]}" --output "$out.rtb" "${deps[@]}" --export-output "$out.rtg" entry/src/main.rt
run_step theorem "${args[@]}" --library-crates "$lib_crates" --output "$out.theorem" \
    "${theorem_common[@]}" --interface "$dep.rti" --interface "$lib.rti" "${std_codegen[@]}" --codegen-interface "$dep.rtc" --codegen-interface "$lib.rtc" \
    --contracts "$dep.contracts" --contracts "$lib.contracts" "${specs[@]}" "${proofs[@]}" entry/src/main.rt
run_verdict entry cli evolve entry
write_proof_hashes "$work/proofs.sha256" cli evolve entry
mkdir -p "$work/evidence"/{cli,evolve,entry}
for name in cli evolve; do
    cp "$work/$bin_root/$name/$name".{rti,rtc,contracts,contracts.below,contracts.records,contracts.layouts,rtb,theorem,rtg} "$work/evidence/$name/"
done
cp "$work/$bin_root"/entry/entry.{rtb,theorem,rtg} "$work/evidence/entry/"
cp "$work/$out.verdict" "$work/program"
test -s "$work/program" && test -x "$work/program"
