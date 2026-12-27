#!/usr/bin/env bash
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
evolve="$here/../../../../evolve"
trial="$(mktemp -d "${TMPDIR:-/tmp}/evolve-lean-trial.XXXXXX")"
trap 'rm -rf "$trial"' EXIT
cp -R "$here/library" "$trial/library"
printf 'library library\nprover lean\n' > "$trial/evolve.host"
export EVOLVE_HOST="$trial"
{
  for name in words word_facts evens; do
    "$evolve" declare "$name" 2>&1 | sed "s|$trial|TRIAL|"
    sed 's/^/  /' "$trial/library/$name/package.evolve"
  done
  "$evolve" admit words word_facts evens | tail -n 3
  "$evolve" ask -p "$here/problem" offers
  "$evolve" ask -p "$here/problem" enable '(yield)' word_facts.low_fold 0 forth
  "$evolve" keep "$trial/kept" evens | sed 's/[0-9][0-9]*/N/'
  sed -i 's/Even (2 \* n)/Even (4 * n)/' "$trial/library/evens/Lib.lean"
  "$evolve" admit evens 2>&1 | grep -E '^evolve:|error' | sed 's/^.*error: //'
  for name in admits assumes claims strays borrows evaluates; do
    cp -R "$here/wrong/$name" "$trial/library/"
    "$evolve" admit "$name" 2>&1 | grep -vE 'warning|^$' | tail -n 2 || true
    rm -r "$trial/library/$name"
  done
  "$evolve" realize -p "$here/problem" made "$trial/made" 2>&1 || true
} > "$trial/reply" || true
if [ "${1:-}" = --record ]; then
  cp "$trial/reply" "$here/reply"
elif diff "$here/reply" "$trial/reply"; then
  printf 'same     lean\n'
else
  exit 1
fi
[ -n "${EVOLVE_TRUST_LEAN:-}" ] || [ ! -e /tmp/evolve-lean-was-here ] || { printf 'DIFFERS  a package reached outside its sandbox\n'; exit 1; }
