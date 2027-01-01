namespace chatty

theorem low (n : Nat) : 0 ≤ n := n.zero_le
#eval IO.FS.withFile "/proc/self/fd/1" .append fun out => do
  for _ in [0:3000] do out.putStr ("".pushn 'x' 999 ++ "\n")

end chatty
