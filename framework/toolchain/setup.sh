set -euo pipefail
umask 077
dest="$(realpath -m -- "${1:?pass a fresh directory}")"
test ! -e "$dest"
bash framework/toolchain/install.sh "$dest"
unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN SDK_GH_TOKEN
mkdir "$dest/source"
tar --no-same-owner --no-same-permissions -xzf "$dest/source.tar.gz" --strip-components=1 -C "$dest/source"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/evolve-antt.XXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
export CARGO_TARGET_DIR="$scratch/build"
export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 CARGO_PROFILE_RELEASE_OPT_LEVEL=2
(
  cd "$dest/source/antt"
  cargo build --release --locked -p antt
)
install -m 0500 "$scratch/build/release/antt" "$dest/antt"
printf 'export EVOLVE_SDK_DIR=%q\nexport EVOLVE_SOURCE=%q\nexport ANTT=%q\n' \
  "$dest/sdk" "$dest/source" "$dest/antt" > "$dest/env"
if test -f "$dest/bwrap"; then printf 'export EVOLVE_BWRAP=%q\n' "$dest/bwrap" >> "$dest/env"; fi
printf 'source %q\n' "$dest/env"
