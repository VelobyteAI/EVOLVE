#!/usr/bin/env bash
set -uo pipefail

evolve="$1" own="$2" small="$3" claim="$4"
if [ -z "${EVOLVE_SMALL:-}" ]; then
  mkdir -p "$small"
  mib="$(($(du -sm "$own" | cut -f1) + 64))"
  exec bwrap --dev-bind / / --size "$((mib * 1048576))" --tmpfs "$small" --setenv EVOLVE_SMALL "$mib" bash "$0" "$@"
fi
cp -a "$own" "$small/home"
export EVOLVE_HOME="$small/home"
undecided=0
for left in 0 16 64 256 1024 4096; do
  rm -rf "${small:?}/home"/{lean,lean_judged,lean_given} "${small:?}/home/stamps/$claim" "${small:?}/home/work/bazel-out/k8-fastbuild/bin/$claim"
  head -c "$((($(df --output=avail -B1024 "$small" | tail -n 1) - left) * 1024))" /dev/zero > "$small/filler"
  code=0
  "$evolve" admit "$claim" > "$small.said" 2>&1 || code="$?"
  [ "$code" -ne 75 ] || undecided=$((undecided + 1))
  [ "$code" -eq 0 ] || [ "$code" -eq 75 ] || printf 'with %s KiB left a true claim ended with %s: %s\n' "$left" "$code" "$(tail -n 1 "$small.said")"
  rm "$small/filler"
  "$evolve" admit "$claim" 2>&1 | grep -qxF "(verified $claim)" || printf 'after %s KiB a true claim is not admitted with room again\n' "$left"
done
if [ "$undecided" -ge 3 ]; then printf 'a true claim on a full disk is left undecided, and admitted once there is room\n'; else printf 'the disk was hardly ever full\n'; fi
