set -euo pipefail
root="$PWD"
work="$1"
sdk_dir="$EVOLVE_SDK_DIR"
source "$root/framework/toolchain/sdk.sh"

verify_pinned_sdk
load_sdk_flags
mkdir -p "$work/$bin_root"/{cli,evolve,entry}
if [ "$#" -ne 1 ]; then cp -r "$2/parts" "$work/parts"; fi
parts=(laws)
for path in "$work"/parts/unit_*; do
    if [ -d "$path" ]; then parts+=("${path##*/}"); fi
done
libraries=(cli "${parts[@]}" evolve)
for name in "${parts[@]}"; do
    mkdir -p "$work/$bin_root/$name"
    cp -r "$work/parts/$name" "$work/$name"
done
mkdir -p "$work/cli"
cp -r "$EVOLVE_SOURCE"/rattle/examples/zlib/cli/{src,proofs,specs} "$work/cli/"
(cd "$work/cli" && sha256sum -c --quiet "$root/framework/toolchain/cli.sha256")
if [ "$#" -eq 1 ]; then
    if [ ! -d "$work/entry" ]; then
        mkdir -p "$work/entry"/{src,proofs}
        cp "$root/framework/toolchain/main.rt" "$work/entry/src/main.rt"
        cp "$root/framework/toolchain/Entry.antt" "$work/entry/proofs/Lib.antt"
    fi
    prepare() {
        if [ -d "$work/reuse/$1" ]; then
            cp -r "$work/reuse/$1" "$work/$bin_root/"
            printf 'reuse %s\n' "$1" >> "$work/build-commands.txt"
        else
            compile_lib "$@"
        fi
    }
    prepare cli
    prepare laws
    for name in "${parts[@]:1}"; do prepare "$name" laws; done
    compile_lib evolve "${parts[@]}"
else
    cp -r "$2/evolve" "$work/evolve"
    for name in "${libraries[@]}"; do cp -r "$2/evidence/$name" "$work/$bin_root/"; done
fi
out="$bin_root/entry/entry"
collect_crate_specs entry specs
collect_crate_proofs entry proofs
specs=("${specs[@]/#--antt/--spec}")
args=(--crate-name entry --threads 6)
deps=("${std_imports[@]}" "${std_codegen[@]}")
contracts=()
for name in "${libraries[@]}"; do
    part="$bin_root/$name/$name"
    deps+=(--interface "$part.rti" --codegen-interface "$part.rtc")
    contracts+=(--contracts "$part.contracts")
done
run_step bodies "${args[@]}" --output "$out.rtb" "${deps[@]}" --export-output "$out.rtg" entry/src/main.rt
run_step theorem "${args[@]}" --library-crates "$lib_crates" --output "$out.theorem" \
    "${theorem_common[@]}" "${deps[@]}" "${contracts[@]}" "${specs[@]}" "${proofs[@]}" entry/src/main.rt
run_verdict entry "${libraries[@]}" entry
write_proof_hashes "$work/proofs.sha256" "${libraries[@]}" entry
mkdir -p "$work/evidence/entry"
for name in "${libraries[@]}"; do
    mkdir -p "$work/evidence/$name"
    cp "$work/$bin_root/$name/$name".{rti,rtc,contracts,contracts.below,contracts.records,contracts.layouts,rtb,theorem,rtg} "$work/evidence/$name/"
done
cp "$work/$bin_root"/entry/entry.{rtb,theorem,rtg} "$work/evidence/entry/"
cp "$work/$out.verdict" "$work/program"
test -s "$work/program" && test -x "$work/program"
