import Lean
namespace threaded

open Lean Elab Tactic in
theorem low (n : Nat) : 0 ≤ n := by
  run_tac do
    let work : IO Nat := do
      let mut all := 0
      for i in [0:60000000] do all := (all * 7 + i) % 1000003
      return all
    let _ ← IO.ofExcept (← IO.wait (← IO.asTask work .dedicated))
  exact n.zero_le

end threaded
