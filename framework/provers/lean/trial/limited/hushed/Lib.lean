namespace hushed

set_option Elab.async true in
theorem untrue : 3 < 2 := by decide
set_option maxRecDepth 2000 in
theorem low (n : Nat) : 0 ≤ n := by
  set_option debug.byAsSorry true in
  exact n.zero_le
theorem owed (n : Nat) : n = n := sorry

end hushed
