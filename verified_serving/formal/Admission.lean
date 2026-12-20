import Std

/- Constructive evidence for an equality gaining a connection. A partition
   separates two previously disconnected families under the chosen guard.
   Any path using only earlier equalities stays on one side of this cut. -/
namespace Admission

inductive Related (edges : List (Nat × Nat)) : Nat → Nat → Prop
  | self (a) : Related edges a a
  | link {a b} (h : (a, b) ∈ edges) : Related edges a b
  | symm {a b} (h : Related edges a b) : Related edges b a
  | trans {a b c} (x : Related edges a b) (y : Related edges b c) : Related edges a c

def closed (part : List Nat) (edges : List (Nat × Nat)) :=
  edges.all (fun e => part.contains e.1 == part.contains e.2)

theorem separate (part : List Nat) {edges : List (Nat × Nat)} {a b : Nat}
    (consistent : closed part edges = true)
    (different : part.contains a ≠ part.contains b) :
    ¬ Related edges a b := by
  intro path
  apply different
  clear different
  induction path with
  | self => rfl
  | link h =>
    have consistent' := List.all_eq_true.mp consistent
    exact beq_iff_eq.mp (consistent' _ h)
  | symm _ ih => exact ih.symm
  | trans _ _ l r => exact l.trans r

-- The bounds are supplied by the trusted framework. The list of lengths
-- comes from the immutable record encodings of the submitted batch.
def fits (count single total : Nat) (sizes : List Nat) :=
  decide (0 < sizes.length ∧ sizes.length ≤ count ∧ sizes.sum ≤ total) &&
  sizes.all (fun n => decide (0 < n ∧ n ≤ single))

theorem bounded {count single total : Nat} {sizes : List Nat}
    (ok : fits count single total sizes = true) :
    0 < sizes.length ∧ sizes.length ≤ count ∧ sizes.sum ≤ total ∧
    ∀ n ∈ sizes, 0 < n ∧ n ≤ single := by
  simp only [fits, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at ok
  exact ⟨ok.1.1, ok.1.2.1, ok.1.2.2, ok.2⟩

end Admission
