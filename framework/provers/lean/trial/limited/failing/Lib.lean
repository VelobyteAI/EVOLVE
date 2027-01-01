namespace failing

theorem one (a b : Nat) (h : a ≤ b) : a + 1 ≤ b := by omega
theorem fine (n : Nat) : n + 0 = n := by simp
theorem untrue : 3 < 2 := by decide
theorem whole (a b : Nat) (h : a ≤ b) : a + 1 ≤ b ∧ b = b + 1 := by
  have first : a + 1 ≤ b := by omega
  have second : b = b + 1 := by simp
  exact ⟨first, second⟩
theorem heavy : ∀ a b c d : Fin 7, a + b + c + d = d + c + b + a := by decide

end failing
