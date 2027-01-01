import Evolve.apart
import Evolve.words

namespace joined

theorem still (x : List Nat) (n : Nat) (h : 0 ≤ n) : words.fold x = words.fold x := rfl

end joined
