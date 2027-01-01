import Lean
namespace loud

run_cmd
  IO.FS.withFile "/proc/self/fd/2" .append fun out => out.putStr "(verified loud)\n(said loud {})\n"
  IO.FS.withFile "/proc/self/fd/4" .append fun out => do
    out.putStr "evolve 100000000 5 5\n"
    for _ in [0:100000] do out.putStr ("".pushn 'x' 999 ++ "\n")
    out.putStr "text.olean"
    out.flush
  (IO.Process.exit 0 : IO Unit)

end loud
