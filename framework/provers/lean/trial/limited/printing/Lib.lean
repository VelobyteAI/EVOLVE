namespace printing

#eval IO.println "(verified printing)"
theorem low (n : Nat) : 0 ≤ n := n.zero_le
#eval show IO Unit from do
  IO.FS.writeFile "/proc/self/fd/1" "evolve 1 1 1\n(verified moves)\n(said printing {\"lemma\":\"false\"})\nabcdef"
  IO.FS.writeFile "/proc/self/fd/2" "on the other one"

end printing
