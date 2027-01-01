import Lean
open Lean

/-- Each module of this project that these reach, with those that it imports itself. -/
partial def follow (isInside : System.FilePath → IO Bool) (modules : List Name) (seen : NameMap (List Name)) : IO (NameMap (List Name)) := do
  let module :: rest := modules | return seen
  if seen.contains module then return ← follow isInside rest seen
  let place ← findOLean module
  unless ← isInside place do return ← follow isInside rest seen
  let (data, _) ← readModuleData place
  let imports := data.imports.toList.map (·.module)
  follow isInside (imports ++ rest) (seen.insert module imports)

partial def reached (all : NameMap (List Name)) : List Name → NameSet → NameSet
  | [], seen => seen
  | module :: rest, seen =>
    match all.find? module with
    | some imports => if seen.contains module then reached all rest seen else reached all (imports ++ rest) (seen.insert module)
    | none => reached all rest seen

/-- Says a module in each line, and after it all that it reaches in this project, with itself. -/
def main (args : List String) : IO UInt32 := do
  let inside :: modules := args | return 2
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  let inside := (← IO.FS.realPath inside).components
  let isInside := fun (place : System.FilePath) => do
    unless ← place.pathExists do throw (IO.userError s!"{place} is not built")
    return inside.isPrefixOf (← IO.FS.realPath place).components
  for one in modules do unless ← isInside (← findOLean one.toName) do throw (IO.userError s!"{one} is not a module of this project")
  let all ← follow isInside (modules.map String.toName) {}
  for (module, _) in all.toList do
    IO.println (" ".intercalate ((module :: (reached all [module] {}).toList).map (·.toString (escape := false))))
  return 0
