import Lean
import Lean.Replay
open Lean

/-! Lean's kernel checks a project's own modules again. What they rest on is loaded once, and a module is checked on the checked form of the modules below it.
A module that shares a name with one that is already there can't be checked beside it, and neither can a module above such a one. It is only named here, as apart, and gets a process of its own:
with `--apart`, that loads what the module imports and nothing else. The memory for it goes when that process ends. With `--together` only the loading of all of them is tried. -/

def constantsOf (data : ModuleData) : Std.HashMap Name ConstantInfo := Id.run do
  let mut news : Std.HashMap Name ConstantInfo := {}
  for name in data.constNames, info in data.constants do news := news.insert name info
  return news

partial def inOrder (own : Std.HashMap Name ModuleData) : List Name → NameSet × Array Name → NameSet × Array Name
  | [], state => state
  | name :: rest, (seen, order) =>
    match own[name]? with
    | some data =>
      if seen.contains name then inOrder own rest (seen, order) else
        let (seen, order) := inOrder own (data.imports.toList.map (·.module)) (seen.insert name, order)
        inOrder own rest (seen, order.push name)
    | none => inOrder own rest (seen, order)

def importsOf (data : ModuleData) : List Name := data.imports.toList.map (·.module)

set_option linter.deprecated false in
def reached (names : List Name) : IO Environment := importModules (names.eraseDups.toArray.map fun module => { module }) {}

def told (module : Name) (check : IO α) : IO (Option α) := do
  try
    let done ← check
    IO.println s!"(checked {module})"
    return some done
  catch problem =>
    IO.println s!"(refused {module}: {problem})"
    return none

def main (args : List String) : IO UInt32 := do
  let words := args.filter (· != "--")
  let modules := (words.filter (!·.startsWith "--")).map String.toName
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  if words.contains "--together" then
    try
      discard <| reached modules
      IO.println "(together)"
      return 0
    catch problem =>
      if (toString problem).splitOn "already contains" |>.length |> (· > 1) then
        IO.println s!"(refused two modules that give one name two meanings: {problem})"
      throw problem
  let mut own : Std.HashMap Name ModuleData := {}
  for module in modules do own := own.insert module (← readModuleData (← findOLean module)).1
  if words.contains "--apart" then
    for (module, data) in own.toList do
      if (← told module do (← reached (importsOf data)).replay (constantsOf data)).isNone then return 1
    return 0
  let mut checked ← reached (modules.flatMap fun module => ((own[module]?.map importsOf).getD []).filter (!own.contains ·))
  let mut shown : Std.HashSet Name := {}
  let mut apart : NameSet := {}
  let mut status : UInt32 := 0
  for module in (inOrder own modules ({}, #[])).2 do
    let some data := own[module]? | continue
    let names := data.constNames.map privateToUserName
    if data.constNames.any checked.contains || names.any shown.contains || (importsOf data).any apart.contains then
      apart := apart.insert module
      IO.println s!"(apart {module})"
    else
      match ← told module (checked.replay (constantsOf data)) with
      | some next => checked := next
      | none => status := 1
      shown := shown.insertMany names
  return status
