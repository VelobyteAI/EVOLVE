#!/usr/bin/env bash
set -uo pipefail

evolve="$1" own="$2" small="$3" levels=16
shift 3
if [ -z "${EVOLVE_SMALL:-}" ]; then
  mkdir -p "$small"
  EVOLVE_HOME="$own" "$evolve" keep "$small.kept" "$@" > /dev/null
  EVOLVE_HOME="$small.taken" "$evolve" kept "$small.kept" > /dev/null || exit 1
  kib="$(($(du -sk "$small.taken" | cut -f1) * 2))"
  rm -rf "${small:?}.taken"
  need="$(du -skc "${@/#/$own/work/bazel-out/k8-fastbuild/bin/}" | tail -n 1 | cut -f1)"
  exec bwrap --dev-bind / / --size "$(((kib + 65536) * 1024))" --tmpfs "$small" --setenv EVOLVE_SMALL "$need" bash "$0" "$evolve" "$own" "$small" "$@"
fi
failed=0 broken=0
for ((level = 0; level < levels; level++)); do
  rm -rf "${small:?}"/*
  mkdir "$small/home"
  EVOLVE_HOME="$small/home" "$evolve" kept "$small.kept" > "$small.said" 2>&1 || { printf 'at level %s the proofs were not taken over (status %s): %s\n' "$level" "$?" "$(tail -n 3 "$small.said")"; broken=1; }
  rm -rf "${small:?}"/home/work/bazel-out/k8-fastbuild/bin/*
  free="$((EVOLVE_SMALL * level / levels))"
  head -c "$((($(df --output=avail -B1024 "$small" | tail -n 1) - free) * 1024))" /dev/zero > "$small/filler"
  for name in "$@"; do EVOLVE_HOME="$small/home" "$evolve" artifacts "$name" > /dev/null 2>&1 || failed=$((failed + 1)); done
  rm "$small/filler"
  for name in "$@"; do
    EVOLVE_HOME="$small/home" "$evolve" artifacts "$name" > /dev/null 2>&1 || true
    diff -r "$own/work/bazel-out/k8-fastbuild/bin/$name" "$small/home/work/bazel-out/k8-fastbuild/bin/$name" > /dev/null || { printf 'at level %s %s was unpacked by half\n' "$level" "$name"; broken=1; }
  done
done
[ "$failed" -ge 3 ] || { printf 'the disk was full only %s times\n' "$failed"; broken=1; }
[ "$broken" -eq 0 ] || exit 1
printf 'proofs unpacked on a full disk are whole once there is room\n'
