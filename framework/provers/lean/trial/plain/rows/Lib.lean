
noncomputable section

namespace rows

def Row (n : Nat) : Type := Fin n → Nat
def times (a b : Nat) : Nat := Nat.mul a b
def total (a b : Nat) : Nat := Nat.add a b

end rows
