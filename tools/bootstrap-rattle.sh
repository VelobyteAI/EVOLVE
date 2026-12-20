#!/usr/bin/env bash
# For a fresh, explicitly requested research toolchain. This is never run on a submission.
set -euo pipefail
dest=${1:?supply a new toolchain directory outside the checkout}
revision=3237c1496bb7566637d2bacf51c67d8c984d4e56
mkdir "$dest"
cd "$dest"
curl --fail --silent --show-error --location --retry 3 \
    "https://codeload.github.com/anthropics/rattle/tar.gz/$revision" -o source.tar.gz
echo '4e5d430bc3da0ac290af65d97899923e08cb2941e95258d198666c8b752446f0  source.tar.gz' | sha256sum --check -
tar xzf source.tar.gz --strip-components=1
cd rattle
./bootstrap.sh
sha256sum build/rattle
