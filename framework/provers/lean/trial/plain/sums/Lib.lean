import Evolve.rows

namespace sums

def helper (n : Nat) : Nat := n

theorem swapped (a b : Nat) : rows.total a b = rows.total b a := Nat.add_comm a b

end sums
