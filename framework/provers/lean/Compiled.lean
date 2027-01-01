import EvolveProver.Export
open Lean

/-! Whether a compiled file holds the constants that the text beside it gives, and imports only what it is said to import.
A proof is bound to the modules that the package is said to import, so no other may have a part in it. -/

def main (args : List String) : IO UInt32 := do
  let compiled :: text :: said := args.filter (· != "--") | return 2
  let (data, _) ← readModuleData compiled
  for one in data.imports do unless one.module == `Init || said.contains (one.module.toString (escape := false)) do return 1
  unless ← isAsWritten compiled text do return 1
  IO.println (if ← isQuiet compiled then "(the same)" else "(the same, and it runs where it is imported)")
  return 0
