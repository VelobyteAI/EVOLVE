set -euo pipefail
umask 077
dest="$(realpath -m -- "${1:?pass a fresh directory}")"
test ! -e "$dest"
if [[ -n "${EVOLVE_PREPARED_ANTT_SHA256:-}" ]]; then
  [[ "$EVOLVE_PREPARED_ANTT_SHA256" =~ ^[a-f0-9]{64}$ ]]
  kit="${2:-/opt/evolve/rattle-3237c1496bb7}"
  test -d "$kit" && test "$kit" = "$(realpath -e -- "$kit")" || exit 1
  source framework/toolchain/sdk.sh
  sdk_dir="$kit/sdk"
  for part in antt bwrap; do
    test ! -L "$kit/$part" && test -f "$kit/$part" && test -x "$kit/$part" || exit 1
  done
  printf '%s  %s\n' "$EVOLVE_PREPARED_ANTT_SHA256" "$kit/antt" "$bwrap_sha" "$kit/bwrap" |
    sha256sum -c --quiet
  verify_pinned_sdk
  node --input-type=module -e 'import { sourceIdentity } from "./framework/host/kit.mjs"; sourceIdentity(process.argv[1])' "$kit/source"
  mkdir -m 0700 -- "$dest"
  printf 'export EVOLVE_SDK_DIR=%q\nexport EVOLVE_SOURCE=%q\nexport ANTT=%q\nexport EVOLVE_BWRAP=%q\n' \
    "$sdk_dir" "$kit/source" "$kit/antt" "$kit/bwrap" > "$dest/env"
  printf 'source %q\n' "$dest/env"
  exit 0
fi
test "$#" = 1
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
