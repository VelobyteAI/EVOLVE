import Boards
namespace squares
abbrev Square := Cell 64
abbrev Squares := List Square
abbrev reaches := @Reach Square
abbrev size := @List.length Square
abbrev Side := Boards.Side
abbrev Moves := Boards.Moves
def First (s : Boards.Side) : Prop := Moves s
def rank (s : Square) : Nat := s.at_ / 8
def Same (a b : Square) : Prop := rank a = rank b
theorem same_refl (a : Square) : Same a a := rfl
theorem same_flip (a b : Square) (h : Same a b) : Same b a := h.symm
theorem first_moves (s : Side) (h : First s) : Boards.Moves s := h
theorem low (s : Square) : rank s < 8 := by
  have := s.within
  simp only [rank]; omega
theorem reached (a b : Square) (h : a = b) : Reach Same a b := .inl h
theorem sized (l : Squares) : l.length = l.length := rfl
theorem some_rank (s : Square) : ∃ n, rank s = n := ⟨_, rfl⟩
end squares
