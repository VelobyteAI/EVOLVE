#!/usr/bin/env bash
set -uo pipefail

evolve="$1" project="$2" last='exec "$real" "$@"'

twin() {
  { [ -z "${2:-}" ] || printf 'import Lean\n'
    printf 'import Chessy.Terms\n\nprivate theorem shared : True := trivial\ntheorem twin_%s : True := shared\n' "$1"
    [ -z "${2:-}" ] || printf 'open Lean Elab Command in\nset_option debug.skipKernelTC true in\nrun_cmd liftCoreM <| addDecl (.thmDecl { name := `wrong, levelParams := [], type := .const ``False [], value := .const ``True.intro [] })\n'
  } > "$project/Chessy/Twin$1.lean"
}

built() {
  (cd "$project" && lake build) > /dev/null 2>&1 || printf 'the project does not build\n'
}

asked() {
  local code=0 said
  rm -rf "$EVOLVE_HOME/lean_base"
  said="$("$evolve" admit moves 2>&1)" || code="$?"
  printf '%s: %s, %s\n' "$1" "$code" "$(grep -E '^(evolve:|\(verified)' <<< "$said" | tail -n 1 | cut -c1-300)"
}

cp "$project/Chessy.lean" "$project/evolve.host" "$EVOLVE_HOME/"
for one in A B C; do
  twin "$one"
  printf 'base Chessy.Twin%s\n' "$one" >> "$project/evolve.host"
done
{ printf 'import Chessy.Twin%s\n' A B C; cat "$EVOLVE_HOME/Chessy.lean"; } > "$project/Chessy.lean"
built
asked "modules that share a name"
grep '^(apart ' "$EVOLVE_HOME"/lean_base/*/answers
bin="$(echo "$EVOLVE_HOME"/lean_programs/*/bin)"
mv "$bin/Base" "$bin/Base.real"
while IFS='|' read -r name step; do
  printf '#!/bin/bash\nreal="$(dirname "$0")/Base.real"\n%s\n%s\n' "$step" "$last" > "$bin/Base"
  chmod +x "$bin/Base"
  asked "$name"
done << 'EOF'
a check that is killed|[[ "$*" != *"--apart Chessy.TwinB"* ]] || kill -KILL $$
a check that crashes|[[ "$*" != *"--apart Chessy.TwinB"* ]] || kill -SEGV $$
a check that says nothing|[[ "$*" != *"--apart Chessy.TwinB"* ]] || exit 0
a check that answers for another module|[[ "$*" != *"--apart Chessy.TwinB"* ]] || exec "$real" --apart Chessy.TwinC
an answer that is cut short|[[ "$*" == *"--"[at]* ]] || { "$real" "$@" | head -n 2; exit 0; }
no word on whether all go together|[[ "$*" != *"--together"* ]] || exit 0
EOF
mv "$bin/Base.real" "$bin/Base"
twin B wrong
built
asked "a wrong module that is checked apart"
cp "$EVOLVE_HOME/Chessy.lean" "$project/"
for one in B C; do printf 'import Chessy.Terms\n\ntheorem of_both : "%s" = "%s" := rfl\n' "$one" "$one" > "$project/Chessy/Twin$one.lean"; done
(cd "$project" && lake build Chessy Chessy.TwinA Chessy.TwinB Chessy.TwinC) > /dev/null 2>&1 || printf 'the project does not build\n'
asked "two modules that give one name two meanings"
cp "$EVOLVE_HOME/evolve.host" "$project/"
rm "$project"/Chessy/Twin*.lean
built
asked "without them"
