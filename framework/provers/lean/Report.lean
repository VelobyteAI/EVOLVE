import Lean
import Lean.Replay
open Lean Meta

structure Found where
  axioms : Std.HashMap Name (Array Name) := {}

def usedBy (info : ConstantInfo) : Array Name :=
  match info with
  | .inductInfo of => info.getUsedConstantsAsSet.toArray ++ of.ctors.toArray
  | _ => info.getUsedConstantsAsSet.toArray

def unitOf (env : Environment) (name : Name) : Name :=
  let first := fun (among : List Name) => among.headD name
  match env.find? name with
  | some (.inductInfo of) => first of.all
  | some (.recInfo of) => first of.all
  | some (.ctorInfo of) => match env.find? of.induct with
    | some (.inductInfo type) => first type.all
    | _ => of.induct
  | _ => name

def belowUnit (env : Environment) (unit : Name) : Array Name := Id.run do
  let some info := env.find? unit | return #[]
  let members := match info with
    | .inductInfo of => of.all ++ of.all.flatMap fun one => match env.find? one with
      | some (.inductInfo type) => type.ctors
      | _ => []
    | _ => [unit]
  let mut below : NameSet := {}
  for member in members do
    if let some one := env.find? member then
      for used in usedBy one do
        let other := unitOf env used
        if other != unit then below := below.insert other
  return below.toArray

partial def settled (env : Environment) : List (Name × Bool) → Std.HashMap Name (Array Name) → Std.HashMap Name (Array Name)
  | [], found => found
  | (name, true) :: rest, found =>
    let own : NameSet := match env.find? name with
      | some (.axiomInfo _) => ({} : NameSet).insert name
      | _ => {}
    let all := (belowUnit env name).foldl (fun all one => (found.getD one #[]).foldl (·.insert ·) all) own
    settled env rest (found.insert name all.toArray)
  | (name, false) :: rest, found =>
    if found.contains name then settled env rest found
    else
      let found := found.insert name #[]
      let open_ := (belowUnit env name).toList.filter (!found.contains ·)
      settled env (open_.reverse.map (·, false) ++ (name, true) :: rest) found

def axiomsOf (env : Environment) (name : Name) : StateM Found (Array Name) := do
  let start := unitOf env name
  modify fun found => { axioms := settled env [(start, false)] found.axioms }
  return (← get).axioms.getD start #[]

def isWritten (name : Name) : Bool :=
  !name.isInternalDetail && !isPrivateName name

def seenThrough (env : Environment) (isShown isLocal : Name → Bool) (start : Name) (info : ConstantInfo) : NameSet × NameSet := Id.run do
  let mut near : NameSet := {}
  let mut far : NameSet := {}
  let mut passed : NameSet := ({} : NameSet).insert start
  let mut stack := (usedBy info).toList
  while !stack.isEmpty do
    let one := stack.head!
    stack := stack.tail!
    if passed.contains one then continue
    passed := passed.insert one
    if isLocal one then
      if isShown one then near := near.insert one
      else if let some hidden := env.find? one then stack := (usedBy hidden).toList ++ stack
    else if isWritten one then far := far.insert one
  return (near, far)

def kindOf : ConstantInfo → String
  | .thmInfo _ => "theorem"
  | .defnInfo _ => "definition"
  | .inductInfo _ => "inductive"
  | .axiomInfo _ => "axiom"
  | .opaqueInfo _ => "opaque"
  | .ctorInfo _ => "constructor"
  | .recInfo _ => "recursor"
  | .quotInfo _ => "quotient"

def names (all : Array Name) : Json :=
  toJson ((all.map toString).qsort (· < ·)).toList.eraseReps

set_option linter.deprecated false in
unsafe def main (args : List String) : IO UInt32 := do
  let alone := args.contains "--alone"
  let recheck := alone || args.contains "--recheck"
  let wanted := (args.filter (!·.startsWith "-")).map String.toName
  if wanted.isEmpty then
    IO.eprintln "lake env lean --run Report.lean [--recheck | --alone] MODULE..."
    return 2
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  let here ← IO.FS.realPath (← IO.currentDir)
  let lean := (← IO.FS.realPath (← IO.appDir)).parent.get!.components
  let isLocal := fun (module : Name) => do
    let place := (← IO.FS.realPath (← findOLean module)).components
    let inside := here.components
    return inside.isPrefixOf place && !lean.isPrefixOf place && !(place.drop inside.length).contains "packages"
  enableInitializersExecution
  let env ← importModules (wanted.toArray.map fun module => { module }) {} (loadExts := true)
  let mut mine : Std.HashSet Name := {}
  for module in env.header.moduleNames do if ← isLocal module then mine := mine.insert module
  let context : Core.Context := { fileName := "", fileMap := default, options := {} }
  let own := (env.header.moduleNames.zip env.header.moduleData).filter fun (module, _) => mine.contains module && (!alone || wanted.contains module)
  let mut lines : Std.HashMap Name Nat := {}
  for (module, data) in own do
    for name in data.constNames do
      unless isWritten name do continue
      let (ranges, _) ← (MetaM.run' (findDeclarationRangesCore? name)).toIO context { env }
      if let some found := ranges then lines := lines.insert name found.range.pos.line
  let isLocalName := fun (name : Name) => match env.getModuleIdxFor? name with
    | some at_ => mine.contains env.header.moduleNames[at_.toNat]!
    | none => false
  let mut state : Found := {}
  let mut count := 0
  for (module, data) in own do
    for name in data.constNames.qsort Name.lt do
      let some info := env.find? name | continue
      let some line := lines[name]? | continue
      let (type, _) ← (MetaM.run' do return toString (← ppExpr info.type)).toIO context { env }
      let (axioms, next) := (axiomsOf env name).run state
      state := next
      let (near, far) := seenThrough env lines.contains isLocalName name info
      count := count + 1
      IO.println (Json.mkObj [("module", toJson (toString module)), ("line", toJson line), ("name", toJson (toString name)), ("kind", toJson (kindOf info)),
        ("type", toJson type), ("uses", names near.toArray), ("uses_outside", names far.toArray), ("axioms", names axioms)]).compress
  let modules := env.header.moduleNames.filter mine.contains
  let mut refused := #[]
  if alone && own.size != wanted.length then refused := refused.push s!"{wanted}: not modules of this project"
  if recheck then
    let mut below : Std.HashSet Name := {}
    for (_, data) in own do
      for one in data.imports do unless mine.contains one.module do below := below.insert one.module
    let reached := fun (modules : Std.HashSet Name) => importModules (modules.toArray.map fun module => { module }) {}
    let mut checked ← reached (if alone then {} else below)
    let mut shown : Std.HashSet Name := {}
    for (module, data) in own do
      let mut news : Std.HashMap Name ConstantInfo := {}
      for name in data.constNames, info in data.constants do news := news.insert name info
      let names := data.constNames.map privateToUserName
      let shares := alone || data.constNames.any checked.contains || names.any shown.contains
      below := below.insert module
      try
        if shares then
          discard <| (← importModules data.imports {}).replay news
          unless alone do checked ← reached below
          shown := {}
        else checked ← checked.replay news
      catch problem => refused := refused.push s!"{module}: {problem}"
      unless shares do shown := shown.insertMany names
  IO.println (Json.mkObj [("lean", toJson Lean.versionString), ("local_modules", names modules), ("declarations", toJson count),
    ("trusted_modules", toJson (env.header.moduleNames.size - modules.size)),
    ("rechecked_by_the_kernel", toJson (recheck && refused.isEmpty)), ("refused", toJson refused)]).compress
  return if refused.isEmpty then 0 else 1
