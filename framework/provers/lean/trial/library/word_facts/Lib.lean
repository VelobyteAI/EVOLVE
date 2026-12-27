import Evolve.words
namespace word_facts
open words

def Low (x : List Nat) : Prop := fold x = x

theorem twice_joins (x : List Nat) : twice x = join x x := rfl

theorem foldByte_twice (b : Nat) : foldByte (foldByte b) = foldByte b := by
  unfold foldByte; repeat (first | omega | split)

theorem fold_low (x : List Nat) : Low (fold x) := by
  unfold Low
  induction x with
  | nil => rfl
  | cons b r ih => simp [fold, foldByte_twice, ih]

theorem low_fold (x : List Nat) (h : Low x) : fold x = x := h

theorem small (n : Nat) (h : n ≤ 3) : n + 1 < 5 ∧ n ≤ 2 * 3 := by omega

end word_facts
