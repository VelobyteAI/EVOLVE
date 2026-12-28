at="$OUT/wrong_sort"
mkdir -p "$at/library/shelves/src" "$at/library/shelves/specs" "$at/library/shelves/proofs"
cat > "$at/library/shelves/package.evolve" << 'EOF'
(package shelves
  (use)
  (mean Red () Type)
  (mean Blue () Type)
  (mean Shelf ((A Type)) Type)
  (mean empty ((A Type)) Nat)
  (mean long ((A Type)) (fn (Shelf A) Nat))
  (know filled ((A Type) (l (Shelf A))) () ((same (empty A) (long A l))))
  (impl long_red ((l (Shelf Red))) () (long Red l) Nat total))
EOF
sed 's/^@/#/' > "$at/library/shelves/src/lib.rt" << 'EOF'
#![targets("x86_64-linux")]

pub type Red = u64;
pub type Blue = Vec<u8>;
pub type Shelf<A> = Vec<A>;

@[total]
pub fn long_red(l: &Shelf<Red>) -> u64
    ensures { result ≡ specs.long specs.Red l.now }
{
    match l.as_slice() {
        [] => 0,
        [_, ..] => 0,
    }
}
EOF
cat > "$at/library/shelves/specs/Lib.antt" << 'EOF'
from RattleGenerated.Prelude use List, [], ℕ, ◌∷◌, ◌≡◌
from std.Path use refl

abbrev pub Red : Type 0
Red = ℕ

abbrev pub Blue : Type 0
Blue = List ℕ

abbrev pub Shelf : Type 0 → Type 0
Shelf A = List A

abbrev pub empty : Type 0 → ℕ
empty A = 0

abbrev pub long : (A : Type 0) → Shelf A → ℕ
long A [] = 0
long A (_ ∷ _) = 0

pub filled : (A : Type 0) → (l : Shelf A) → empty A ≡ long A l
filled A [] = refl
filled A (_ ∷ _) = refl
EOF
cat > "$at/library/shelves/proofs/Lib.antt" << 'EOF'
from RattleGenerated.Prelude use ThisTarget
mod proofs ⦃this_target : ThisTarget⦄ where

pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic
EOF
printf '(problem\n  (inputs (b (shelves.Shelf shelves.Blue)) (r (shelves.Shelf shelves.Red)))\n  (wires (c shelves.Red) (w0 (shelves.empty c)))\n  (yield w0 Nat)\n  (promise total))\n' > "$at/problem"
"$EVOLVE" -L "$at/library" admit shelves 2>&1 | tail -n 12
for value in r b; do
  printf '(log (rewrite (w0) shelves.filled 0 forth) (bind l %s))\n' "$value" > "$at/log"
  printf '%s:\n' "$value"
  "$EVOLVE" ask -L "$at/library" -p "$at/problem" -l "$at/log" check 2>&1 | tail -n 4
  "$EVOLVE" ask -L "$at/library" -p "$at/problem" -l "$at/log" buildable 2>&1 | tail -n 2
  "$EVOLVE" realize -L "$at/library" -p "$at/problem" -l "$at/log" chosen "$at/$value" > "$at/said" 2>&1 && printf 'realized\n' || printf 'not realized\n'
  sed "s|$OUT|OUT|g" "$at/said" | tail -n 25
done
rm -r "$at"
