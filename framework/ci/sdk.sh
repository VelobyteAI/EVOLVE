set -euo pipefail

[ "$#" -eq 1 ] || { echo "usage: $0 DEST" >&2; exit 2; }
die() { echo "$1" >&2; exit 1; }
not_symlink() { local p="$1"; while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done; [ ! -L "$p" ]; }
check_tree() { local bad; bad="$(find "$@" -not -type f -not -type d -print -quit)"; [ -z "$bad" ] || die "disallowed file type: $bad"; }

sdk_tag="rattle-3237c1496bb7-linux-x86_64"
sdk_asset="rattle-sdk-1a4905df3398.tar.zst"
sdk_archive_sha="15c606e0a9786a95e1ca3583ee4d4f238641474352d72218d2d6a04f2368b883"
release_sha="1a4905df3398b8d45be753b3dc6a8dca33905c5ad09e8c05b09c300a0d1ee9ec"
rattle_sha="f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
src_url="https://codeload.github.com/anthropics/rattle/tar.gz/3237c1496bb7566637d2bacf51c67d8c984d4e56"
src_sha="4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0"
bwrap_url="https://archive.ubuntu.com/ubuntu/pool/main/b/bubblewrap/bubblewrap_0.9.0-1ubuntu0.3_amd64.deb"
bwrap_deb_len="50436"
bwrap_deb_sha="2461f1beee9cb04c8942739fe1a2b37e7b7c2a3d518f0779dc75f9245baa3094"
bwrap_sha="e318903862396f96de3df57264e0158682b952fd3fb53ac23d876413e7b30f71"

dest_clean="$1"
while [ "${#dest_clean}" -gt 1 ] && [ "${dest_clean%/}" != "$dest_clean" ]; do dest_clean="${dest_clean%/}"; done
[ -n "$dest_clean" ] && [ "$dest_clean" != "/" ] && not_symlink "$dest_clean" || die "invalid DEST"
if [ -e "$dest_clean" ]; then
  [ -d "$dest_clean" ] || die "invalid DEST directory"
else
  dest_parent="$(dirname -- "$dest_clean")"
  not_symlink "$dest_parent" && [ -d "$dest_parent" ] || die "invalid DEST parent directory"
fi
[ ! -e "$dest_clean/sdk" ] && [ ! -L "$dest_clean/sdk" ] || die "DEST/sdk already exists"
[ ! -e "$dest_clean/source.tar.gz" ] && [ ! -L "$dest_clean/source.tar.gz" ] || die "DEST/source.tar.gz already exists"
[ ! -e "$dest_clean/bwrap" ] && [ ! -L "$dest_clean/bwrap" ] || die "DEST/bwrap already exists"

scratch_base="${TMPDIR:-/tmp}"
not_symlink "$scratch_base" && [ -d "$scratch_base" ] || die "invalid TMPDIR"

downloaded_sdk=0
if [ -n "${EVOLVE_SDK_ARCHIVE:-}" ]; then
  not_symlink "$EVOLVE_SDK_ARCHIVE" && [ -f "$EVOLVE_SDK_ARCHIVE" ] || die "invalid EVOLVE_SDK_ARCHIVE"
  sdk_archive="$EVOLVE_SDK_ARCHIVE"
else
  toolchain_repo="${GITHUB_REPOSITORY:-}"
  [ "${EVOLVE_TOOLCHAIN_REPO+set}" = set ] && toolchain_repo="$EVOLVE_TOOLCHAIN_REPO"
  [[ "$toolchain_repo" =~ ^([A-Za-z0-9][A-Za-z0-9.-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "invalid or missing EVOLVE_TOOLCHAIN_REPO"
  downloaded_sdk=1
fi
downloaded_src=0
if [ -n "${EVOLVE_RATTLE_SOURCE:-}" ]; then
  not_symlink "$EVOLVE_RATTLE_SOURCE" && [ -f "$EVOLVE_RATTLE_SOURCE" ] || die "invalid EVOLVE_RATTLE_SOURCE"
  src_archive="$EVOLVE_RATTLE_SOURCE"
else
  downloaded_src=1
fi

work="$(mktemp -d "$scratch_base/evolve-sdk.XXXXXX")"
cleanup_work() {
  if [ -d "$work" ]; then
    find "$work" -type d -exec chmod u+rwx -- {} \; 2>/dev/null || true
    rm -rf -- "$work"
  fi
}
trap cleanup_work EXIT
trap 'exit 130' INT; trap 'exit 143' TERM

if [ "$downloaded_sdk" -eq 1 ]; then
  sdk_archive="$work/$sdk_asset"
  gh release download "$sdk_tag" -R "$toolchain_repo" -p "$sdk_asset" -O "$sdk_archive"
fi
unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN SDK_GH_TOKEN
if [ "$downloaded_src" -eq 1 ]; then
  src_archive="$work/source.tar.gz"
  curl -fsSL --proto '=https' --tlsv1.2 -o "$src_archive" "$src_url"
fi
staged_bwrap=0
if [ "${GITHUB_ACTIONS:-}" = "true" ] || [ "${CI:-}" = "true" ]; then
  command -v dpkg-deb >/dev/null 2>&1 || die "missing dpkg-deb"
  bwrap_deb="$work/bubblewrap.deb"
  curl -q -fsSL --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 60 --max-filesize "$bwrap_deb_len" -o "$bwrap_deb" "$bwrap_url"
  [ "$(wc -c < "$bwrap_deb" | tr -d '[:space:]')" = "$bwrap_deb_len" ] || die "unexpected bubblewrap deb length"
  printf '%s  %s\n' "$bwrap_deb_sha" "$bwrap_deb" | sha256sum -c --quiet
  mkdir -p -- "$work/bwrap"
  dpkg-deb --fsys-tarfile "$bwrap_deb" | tar --no-same-owner --no-same-permissions -xf - -C "$work/bwrap" ./usr/bin/bwrap
  rm -f -- "$bwrap_deb"
  [ ! -L "$work/bwrap/usr/bin/bwrap" ] && [ -f "$work/bwrap/usr/bin/bwrap" ] || die "missing extracted bwrap"
  check_tree "$work/bwrap"
  printf '%s  %s\n' "$bwrap_sha" "$work/bwrap/usr/bin/bwrap" | sha256sum -c --quiet
  chmod 0755 -- "$work/bwrap/usr/bin/bwrap"
  staged_bwrap=1
fi

printf '%s  %s\n' "$sdk_archive_sha" "$sdk_archive" "$src_sha" "$src_archive" | sha256sum -c --quiet
tar_list="$(tar --zstd -tvf "$sdk_archive")"
[ -n "$tar_list" ] || die "empty SDK archive"
while IFS= read -r line; do [[ "$line" == [-d]* ]] || die "disallowed archive entry: $line"; done <<< "$tar_list"

mkdir -p -- "$work/unpack"
tar --zstd --no-same-owner --no-same-permissions -xf "$sdk_archive" -C "$work/unpack"
find "$work/unpack" -type d -exec chmod u+rwx -- {} \;
[ "$downloaded_sdk" -eq 0 ] || rm -f -- "$sdk_archive"

sdk_stage="$work/unpack"
if [ ! -e "$sdk_stage/release.json" ]; then
  shopt -s nullglob; unpack_entries=("$work/unpack"/*); shopt -u nullglob
  [ "${#unpack_entries[@]}" -eq 1 ] && [ ! -L "${unpack_entries[0]}" ] && [ -d "${unpack_entries[0]}" ] && sdk_stage="${unpack_entries[0]}"
fi
[ ! -L "$sdk_stage/release.json" ] && [ -f "$sdk_stage/release.json" ] || die "missing release.json in SDK"
[ ! -L "$sdk_stage/rattle" ] && [ -f "$sdk_stage/rattle" ] && [ -x "$sdk_stage/rattle" ] || die "missing rattle compiler in SDK"
check_tree "$sdk_stage"
(
  cd -- "$sdk_stage"
  printf '%s\n' "$release_sha  release.json" "$rattle_sha  rattle" | sha256sum -c --quiet
  jq -r '.files | to_entries[] | "\(.value | sub("^sha256:";""))  \(.key)"' release.json | sha256sum -c --quiet
)

[ -d "$dest_clean" ] || mkdir -m 0700 -- "$dest_clean"
if [ "$downloaded_src" -eq 1 ]; then mv -- "$src_archive" "$dest_clean/source.tar.gz"; else cp -- "$src_archive" "$dest_clean/source.tar.gz"; fi
if [ "$staged_bwrap" -eq 1 ]; then mv -- "$work/bwrap/usr/bin/bwrap" "$dest_clean/bwrap"; fi
mv -- "$sdk_stage" "$dest_clean/sdk"
