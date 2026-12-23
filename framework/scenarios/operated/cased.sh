here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
host="$OUT/case_host"
rm -rf "$host"
mkdir -p "$host/packages"
cp -R "$here/../candidates/library/plans" "$host/packages/"
printf 'library packages\n' > "$host/evolve.host"
export EVOLVE_HOST="$host"
six="$host/packages/six"
mkdir -p "$six/specs" "$six/src" "$six/proofs" "$six/case" "$host/packages/above/specs"
printf '(package six\n  (use plans)\n  (mean six () (fn Nat Nat))\n  (know six_fits ((v Nat)) () ((plans.Fits v (six v))))\n  (impl six_pass ((v Nat)) () (six v) Nat total))\n' > "$six/package.evolve"
printf 'from Rattle.plans.specs use Fits\nfrom RattleGenerated.Prelude use ℕ\n\nabbrev pub six : ℕ → ℕ\nsix v = 6\n\npub six_fits : (v : ℕ) → Fits v (six v)\nsix_fits v = grind\n' > "$six/specs/Lib.antt"
printf '#![targets("x86_64-linux")]\n\n#[total]\npub fn six_pass(_v: &u64) -> u64\n    ensures { result ≡ specs.six _v.now }\n{\n    6\n}\n' > "$six/src/lib.rt"
cp "$host/packages/plans/proofs/Lib.antt" "$six/proofs/"
printf '(package above\n  (use six)\n  (know six_again ((v Nat)) () ((same (six.six v) 6))))\n' > "$host/packages/above/package.evolve"
printf 'from Rattle.six.specs use six\nfrom RattleGenerated.Prelude use ℕ, ◌≡◌, refl\n\npub six_again : (v : ℕ) → six v ≡ 6\nsix_again v = refl\n' > "$host/packages/above/specs/Lib.antt"
cp "$here/../candidates/problem" "$six/case/problem"
try() {
  printf '%s\n' "$1" > "$six/case/log"
  "$EVOLVE" case six 2>&1
  printf 'status %s\n' "$?"
}
try '(log (bind choice (six.six view)))'
try '(log (bind choice (plans.plan 4 3 view)))'
try '(log (bind choice (six.seven view)))'
rm "$six/case/problem"
"$EVOLVE" case six
printf 'status %s\n' "$?"
rm -rf "$host"
