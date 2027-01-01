#!/usr/bin/env bash
set -uo pipefail

here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
rm -rf "$OUT/proved"
cp -R "$here/library" "$OUT/proved"
export EVOLVE_LIBRARY="$OUT/proved"

asked() {
  EVOLVE_SDK_DIR=/nowhere "$EVOLVE" "$@" 2> "$OUT/said"
  printf 'status %s\n' "$?"
  grep -v '^evolve: leaves out ' "$OUT/said"
}

told() {
  printf '> %s\n' "$1"
  EVOLVE_SDK_DIR=/nowhere "$EVOLVE" proved steady rising
  EVOLVE_SDK_DIR=/nowhere "$EVOLVE" ask --proved closure rising 2>&1 | grep -E '^\(|^evolve: leaves out (steady|rising):'
}

told 'nothing is proved'
EVOLVE_THREADS=1 "$EVOLVE" admit rising 2>&1 | tail -n 1
told 'one is proved, and what the other declares is not'
"$EVOLVE" admit steady 2>&1 | tail -n 1
told 'both are proved'
printf '> names are sorted in another way here\n'
LC_ALL="$(locale -a | grep -m 1 -ixE 'en_US\.utf-?8' || printf C)" "$EVOLVE" proved steady rising 2>&1
sed -i 's/((le a b) (le b c))/((le b c) (le a b))/' "$OUT/proved/steady/package.evolve"
told 'the one below declares something else'
cp "$here/library/steady/package.evolve" "$OUT/proved/steady/package.evolve"
told 'it is as it was'
sed -i 's/(use steady)/(use steady nowhere)/' "$OUT/proved/rising/package.evolve"
told 'the one above cannot be read'
cp "$here/library/rising/package.evolve" "$OUT/proved/rising/package.evolve"
printf '\n' >> "$OUT/proved/steady/specs/Lib.antt"
told 'the one below has other files'
cp "$here/library/steady/specs/Lib.antt" "$OUT/proved/steady/specs/Lib.antt"
printf '> what is proved is not proved again: '
"$EVOLVE" admit steady rising 2>&1 | grep -c '^(proves '
printf '> two that do not use each other stand below one\n'
mkdir "$OUT/beside"
mv "$OUT/proved/apart" "$OUT/proved/joined" "$OUT/beside/"
EVOLVE_LIBRARY="$OUT/proved:$OUT/beside" "$EVOLVE" admit apart joined 2>&1 | tail -n 1
EVOLVE_SDK_DIR=/nowhere EVOLVE_LIBRARY="$OUT/proved:$OUT/beside" "$EVOLVE" proved joined
mv "$OUT/beside/apart" "$OUT/beside/joined" "$OUT/proved/"
EVOLVE_SDK_DIR=/nowhere "$EVOLVE" proved steady apart joined
printf '> one arrives while the question is answered, and what it uses was there before\n'
mv "$OUT/proved/joined" "$OUT/beside/"
cat > "$OUT/arrives.sh" <<HOOK
set -o functrace
trap 'case "\$BASH_COMMAND" in uses_of*) [ ! -d "$OUT/beside/joined" ] || mv "$OUT/beside/joined" "$OUT/proved/" ;; esac' DEBUG
HOOK
BASH_ENV="$OUT/arrives.sh" EVOLVE_SDK_DIR=/nowhere "$EVOLVE" proved steady
[ ! -d "$OUT/beside/joined" ] || printf 'it never arrived, so this showed nothing\n'
EVOLVE_SDK_DIR=/nowhere "$EVOLVE" proved steady joined
printf '> a package is given as a form\n'
printf '(ask closure steady)\n(package mine (use))\n(ask closure mine)\n' | asked session --proved
printf '(ask closure steady)\n(\n  package mine (use))\n' | asked session --proved
asked ask --proved 'closure steady) (package mine (use)'
printf '(package mine (use))\n' > "$OUT/given"
asked ask --proved -p "$OUT/given" closure steady
printf '(ask closure steady)\n(assume (le 1 n))\n' | asked session --proved -p "$here/problem"
rm -rf "$OUT/proved" "$OUT/given" "$OUT/said"
