import Lean
namespace endless

theorem low (n : Nat) : 0 ≤ n := by
  run_tac (do while true do pure ())
  exact n.zero_le

end endless
