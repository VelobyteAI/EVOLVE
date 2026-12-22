#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
mkdir -p "$1/library"
cp -R "$root/evolve" "$root/framework" "$root/.github" "$1/"
while IFS= read -r package; do
  cp -R "$root/library/$package" "$1/library/"
done < "$root/framework/scenarios/packages"
printf '(log)\n' > "$1/evolve.config"
