namespace defined

def heavy : ∀ a b c d : Fin 7, a + b + c + d = d + c + b + a := of_decide_eq_true (Eq.refl true)
theorem low (n : Nat) : 0 ≤ n := n.zero_le

end defined
