import Evolve.words
namespace evens

inductive Even : Nat → Prop
  | zero : Even 0
  | step (n : Nat) (h : Even n) : Even (n + 2)

structure Board where
  size : Nat

def cells (b : Board) : Nat := b.size * b.size

theorem even_twice (n : Nat) : Even (2 * n) := by
  induction n with
  | zero => exact .zero
  | succ k ih => exact .step _ ih

theorem even_add (m n : Nat) (hm : Even m) (hn : Even n) : Even (m + n) := by
  induction hn with
  | zero => exact hm
  | step k _ ih => exact .step _ ih

theorem twice_length (x : List Nat) : (words.twice x).length = x.length + x.length := by simp [words.twice]
theorem cells_big (b : Board) (h : b.size ≥ 2) : 4 ≤ cells b := Nat.mul_le_mul h h
theorem fits (b : Board) (n : Nat) (h : cells b < n) (k : 1 ≤ n) : ¬ n ≤ cells b ∧ 0 < n := ⟨Nat.not_le.mpr h, k⟩

end evens
