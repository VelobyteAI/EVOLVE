namespace words

def foldByte (b : Nat) : Nat := if 65 ≤ b ∧ b ≤ 90 then b + 32 else b
def fold : List Nat → List Nat
  | [] => []
  | b :: r => foldByte b :: fold r
def twice (x : List Nat) : List Nat := x ++ x
def join (x y : List Nat) : List Nat := x ++ y

end words
