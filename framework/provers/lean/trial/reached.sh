#!/usr/bin/env bash
set -uo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
project="$1/project" home="$1/home"
made="$home/work"
mkdir -p "$project/Hall" "$project/library" "$made"
"$EVOLVE_LEAN_DIR/bin/lean" --version | sed -E 's/.*version ([^,]*),.*/leanprover\/lean4:v\1/' > "$project/lean-toolchain"
printf 'name = "hall"\ndefaultTargets = ["Hall", "Shed"]\n[[lean_lib]]\nname = "Hall"\nglobs = ["Hall.+"]\n[[lean_lib]]\nname = "Shed"\n' > "$project/lakefile.toml"
printf 'library library\nprover lean\nlake .\nbase Hall.Floor\nbase Hall.Wall\nbase Hall.Roof\n' > "$project/evolve.host"
printf 'theorem Hall.floor : True := trivial\n' > "$project/Hall/Floor.lean"
printf 'import Hall.Floor\ntheorem Hall.wall : True := Hall.floor\n' > "$project/Hall/Wall.lean"
printf 'theorem Hall.roof : True := trivial\n' > "$project/Hall/Roof.lean"
printf 'theorem shed : True := trivial\n' > "$project/Shed.lean"

package() {
  mkdir -p "$project/library/$1"
  printf '(package %s\n  (in lean)\n  (use%s)\n  (know holds () () ((le 1 %s))))\n' "$1" "${2:+ $2}" "${4:-2}" > "$project/library/$1/package.evolve"
  printf '%s\ntheorem %s.holds : 1 ≤ %s := %s\n' "$3" "$1" "${4:-2}" "${5:-by decide}" > "$project/library/$1/Lib.lean"
}

settles() {
  local name ended=0 order="" why="$1"
  local -a anew=()
  shift
  touch "$home/before"
  for name in "$@"; do order+="$name"$'\t'"$project/library/$name"$'\t'"$([ "$name" != above ] || printf on_wall)"$'\n'; done
  sleep 0.05
  printf '%s' "$order" | bash "$here/../rules.sh" settle "$project" "$home" "$made" > "$home/said" 2>&1 || ended="$?"
  for name in "$@"; do [ ! "$home/stamps/$name" -nt "$home/before" ] || anew+=("$name"); done
  printf '%s: %s, proved now: %s\n' "$why" "$ended" "${anew[*]:-none}"
  [ "$ended" -eq 0 ] || grep '^evolve: ' "$home/said" | tail -n 1
}

builds() {
  (cd "$project" && lake build) > "$home/built" 2>&1 || cat "$home/built"
}

package on_floor "" 'import Hall.Floor -- what it stands on'
package on_wall "" 'import Hall.Wall'
package above on_wall 'import Evolve.on_wall' 2 on_wall.holds
package on_roof "" 'import Hall.Roof'
package free "" ''
all=(on_floor on_wall above on_roof free)
builds
settles 'all for the first time' "${all[@]}"
settles 'again' "${all[@]}"
printf 'theorem Hall.ridge : True := trivial\n' >> "$project/Hall/Roof.lean"
builds
settles 'after the roof changed' "${all[@]}"
printf 'theorem Hall.ground : True := trivial\n' >> "$project/Hall/Floor.lean"
builds
settles 'after the floor changed, on which the wall rests' "${all[@]}"
printf -- '-- a remark\n' >> "$project/Hall/Roof.lean"
builds
settles 'after a remark that no compiled file holds' "${all[@]}"
printf 'import Hall.Wall\nimport Hall.Roof\ntheorem Hall.attic : True := Hall.wall\n' > "$project/Hall/Attic.lean"
printf 'base Hall.Attic\n' >> "$project/evolve.host"
builds
settles 'after a module came that no package imports' "${all[@]}"
sed -i '1i import Hall.Roof' "$project/Hall/Wall.lean"
builds
settles 'after the wall began to rest on the roof' "${all[@]}"
printf 'theorem Hall.top : True := trivial\n' >> "$project/Hall/Roof.lean"
builds
settles 'after the roof changed, on which the wall rests now' "${all[@]}"
printf 'base Shed\n' >> "$project/evolve.host"
settles 'after modules of another first name came' "${all[@]}"
printf 'definitions plain\n' >> "$project/evolve.host"
settles 'after an option changed' "${all[@]}"
package two_in_one "" 'import Hall.Floor import Hall.Roof'
settles 'two imports in one line' two_in_one
programs="$(printf '%s\n' "$home"/lean_programs/*/bin)" base="$(printf '%s\n' "$home"/lean_base/*/below)"
for said in 'Hall.Wall' 'Hall.Floor Hall.Roof' ''; do
  ended=0
  LEAN_PATH="$base" "$programs/Compiled" "$made/on_wall/on_wall.olean" "$made/on_wall/on_wall.text" $said > /dev/null 2>&1 || ended="$?"
  printf 'a file that imports Hall.Wall and is said to import "%s": %s\n' "$said" "$ended"
done
package first "" '' 3
package second "" '' 4
package lie "" '' 0
settles 'a lie at the end, with one judge for all' first second lie
EVOLVE_STAMP_AFTER=0 settles 'the same with a judge for each' first second lie
settles 'those before it once more' first second
