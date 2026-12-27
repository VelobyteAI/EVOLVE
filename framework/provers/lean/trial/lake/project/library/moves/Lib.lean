import Evolve.squares
import Boards
namespace moves
abbrev Near := @Reach (Cell 64)
theorem near_same (a b : Cell 64) (h : a = b) : Near squares.Same a b := .inl h
end moves
