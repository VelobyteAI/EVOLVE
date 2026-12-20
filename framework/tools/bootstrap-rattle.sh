#!/usr/bin/env bash
set -euo pipefail
dest=${1:?supply a new toolchain directory outside the checkout}
revision=3237c1496bb7566637d2bacf51c67d8c984d4e56
mkdir "$dest"
if [[ -n "${EVOLVE_RATTLE_ARCHIVE:-}" ]]; then
    cp -- "$EVOLVE_RATTLE_ARCHIVE" "$dest/compiler.zst"
    (cd "$dest" && echo '49b6285f7c0219828153866068a59ac46b6db778cd1895cff16e9a02999b751b  compiler.zst' | sha256sum --check -)
elif [[ "${GITHUB_ACTIONS:-}" == true ]]; then
    echo "Missing pinned Rattle compiler" >&2
    exit 1
fi
if [[ -n "${EVOLVE_RATTLE_SOURCE:-}" ]]; then
    cp -- "$EVOLVE_RATTLE_SOURCE" "$dest/source.tar.gz"
else
    curl -fsSL --retry 3 "https://codeload.github.com/anthropics/rattle/tar.gz/$revision" -o "$dest/source.tar.gz"
fi
cd "$dest"
echo '4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0  source.tar.gz' | sha256sum --check -
tar xzf source.tar.gz --strip-components=1
cd rattle
if [[ -n "${EVOLVE_RATTLE_ARCHIVE:-}" ]]; then
    mkdir -p build
    zstd --no-progress -dc ../compiler.zst > build/rattle
    echo 'f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  build/rattle' | sha256sum --check -
    chmod 500 build/rattle
else
    ./bootstrap.sh
fi
sha256sum build/rattle
