import Lean
namespace running

run_cmd do
  let mut all := #[]
  for i in [0:100000000] do all := #[i, all.size]

theorem low (n : Nat) : 0 ≤ n := n.zero_le

end running
