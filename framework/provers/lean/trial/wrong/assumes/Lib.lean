axiom assumes.wanted : False
theorem assumes.wrong (x : Nat) : x = x + 1 := assumes.wanted.elim
