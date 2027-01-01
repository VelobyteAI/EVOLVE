namespace helping

theorem sums (a b c : Nat) : a + (b + c) = a + b + c := by
  simp only [← Nat.add_assoc]

theorem products (a b c : Nat) : a * (b * c) = a * b * c := by
  simp only [← Nat.mul_assoc]

end helping
