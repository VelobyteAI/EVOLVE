import Lean
open Lean

partial def follow (isInside : System.FilePath → IO Bool) (modules : List Name) (seen : NameSet) : IO NameSet := do
  let module :: rest := modules | return seen
  if seen.contains module then return ← follow isInside rest seen
  let place ← findOLean module
  unless ← isInside place do return ← follow isInside rest seen
  let (data, _) ← readModuleData place
  follow isInside (data.imports.toList.map (·.module) ++ rest) (seen.insert module)

def main (args : List String) : IO UInt32 := do
  let inside :: modules := args | return 2
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  let inside := (← IO.FS.realPath inside).components
  let isInside := fun (place : System.FilePath) => do
    unless ← place.pathExists do throw (IO.userError s!"{place} is not built")
    return inside.isPrefixOf (← IO.FS.realPath place).components
  for one in modules do unless ← isInside (← findOLean one.toName) do throw (IO.userError s!"{one} is not a module of this project")
  for module in ← follow isInside (modules.map String.toName) {} do IO.println (module.toString (escape := false))
  return 0
