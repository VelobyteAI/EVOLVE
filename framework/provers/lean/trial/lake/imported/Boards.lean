structure Cell (n : Nat) where
  at_ : Nat
  within : at_ < n

class Counted (α : Type) where
  count : Nat

instance : Counted (Cell n) := ⟨n⟩
def Reach {α : Type} (step : α → α → Prop) (a b : α) : Prop := a = b ∨ step a b

namespace Boards
inductive Side where
  | white
  | black
def Moves (s : Side) : Prop := s = .white
end Boards
