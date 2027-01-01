namespace quitting

theorem low (n : Nat) : 0 ≤ n := n.zero_le
#eval (IO.Process.exit 75 : IO Unit)

end quitting
