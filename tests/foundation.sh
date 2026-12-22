set -euo pipefail
root="$(mktemp -d "${TMPDIR:-/tmp}/evolve-foundation.XXXXXX")"
trap 'rm -rf -- "$root"' EXIT
mkdir -p "$root/src/laws"
printf 'pub mod laws\n' > "$root/src/Lib.antt"
printf 'pub mod specs\n' > "$root/src/laws/Lib.antt"
theorems=(
  Relation.answers Inquiry.advertised Match.sameInstances Match.sameOffers Cut.cut Closure.project Closure.witnessesFor
  Closure.wellFormed Enumeration.recovered Saturation.fixed Saturation.publicFacts Saturation.established
  Saturation.provided Release.observe
  Contract.follows Contract.deliversDefault Contract.eventual Coverage.alternatives Coverage.supported Limits.noLongerRoute
  Orders.enumerated Orders.delivered Project.covered Project.exhaustive Project.sameDefault
  History.lift History.progress Encoding.compose Encoding.chain
  Separation.newChoice Separation.newFact Family.additional Continuity.contextual
  Hierarchy.contrary Hierarchy.interpreted Hierarchy.isolated Hierarchy.extends Gain.noSpecialization Gain.noReindexing
)
show=()
for name in "${theorems[@]}"; do show+=(--show "Rattle.laws.specs.$name"); done
if [[ "$#" == 0 ]]; then
  cp -r framework/kernel "$root/src/laws/specs"
else
  cp -r "$1/parts/laws/specs" "$root/src/laws/specs"
  mkdir "$root/src/evolve"
  cp -r "$1/evolve/specs" "$root/src/evolve/specs"
  printf 'pub mod evolve\n' >> "$root/src/Lib.antt"
  printf 'pub mod specs\n' > "$root/src/evolve/Lib.antt"
  generated=(Answer.agrees Checked.checked Run.certify Run.exactSchedule Run.legalOrder Run.original)
  if [[ -f "$1/evolve/specs/Worker.antt" ]]; then generated+=(Worker.correct); fi
  if [[ -f "$1/evolve/specs/Earlier.antt" ]]; then generated+=(Run.previousCaller Run.previousExports); fi
  if grep -q '^pub sameDefault ' "$1/evolve/specs/Session.antt"; then
    generated+=(Session.submitted Session.resolved Session.sameDefault)
  fi
  for name in "${generated[@]}"; do
    show+=(--show "Rattle.evolve.specs.$name")
  done
fi
jq -n --arg lib "$EVOLVE_SOURCE/antt/lib" \
  '{name:"Rattle",mounts:{std:$lib,native:($lib+"/native")},"native-extensions":["nat"]}' > "$root/antt-project.json"
cd "$root"
export ANTT_CACHE_DIR="$root/new"
"$ANTT" check -j 4 src 2>&1 | awk '!/0 rejected, 0 with holes/'
if [[ -n "${ANTT_CORE:-}" ]]; then
  "$ANTT_CORE" --kernel both --allow-native-ext nat --hashes "${show[@]}" "$ANTT_CACHE_DIR" > "$root/rechecked" 2>&1 || {
    tail -n 35 "$root/rechecked"
    exit 1
  }
  if [[ -n "${EVOLVE_CORE_LOG:-}" ]]; then cp "$root/rechecked" "$EVOLVE_CORE_LOG"; fi
  grep -E '^kernel:|^-- content hash of the statement|^-- it rests|^passed' "$root/rechecked"
else
  printf 'Set ANTT_CORE to recheck elaborated terms with both upstream kernels.\n'
fi
