
noncomputable section

namespace few

def Few : Type := Fin 4
def last : Few := Fin.mk 3 (Nat.lt_of_lt_of_le (Nat.lt_succ_self 3) (Nat.le_refl 4))

end few
