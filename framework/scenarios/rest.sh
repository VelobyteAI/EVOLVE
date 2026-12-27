#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
mkdir -p "$1"
for package in "$root"/library/*/; do
  package="$(basename "$package")"
  grep -qxF "$package" "$root/framework/scenarios/packages" || cp -R "$root/library/$package" "$1/"
done
