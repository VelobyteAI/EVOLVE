namespace wrapped

open Nat in
theorem low (n : Nat) : 0 ≤ n := n.zero_le
open Nat in
def lower (n : Nat) : 0 ≤ n := n.zero_le
def plain (n : Nat) : Nat := n + n
set_option maxRecDepth 4000
theorem deep : (List.replicate 300 1).length = 300 := by decide

end wrapped
