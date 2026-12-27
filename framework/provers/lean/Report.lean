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

partial def axiomsOf (env : Environment) (name : Name) : StateM Found (Array Name) := do
  let start := unitOf env name
  let mut stack : List (Name × Bool) := [(start, false)]
  while !stack.isEmpty do
    let (name, isBack) := stack.head!
    stack := stack.tail!
    if isBack then
      let mut all : NameSet := {}
      let known := (← get).axioms
      if let some info := env.find? name then
        if info matches .axiomInfo _ then all := all.insert name
      for one in belowUnit env name do for given in known.getD one #[] do all := all.insert given
      modify fun found => { found with axioms := found.axioms.insert name all.toArray }
    else unless (← get).axioms.contains name do
      modify fun found => { found with axioms := found.axioms.insert name #[] }
      stack := (name, true) :: stack
      for one in belowUnit env name do unless (← get).axioms.contains one do stack := (one, false) :: stack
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

unsafe def main (args : List String) : IO UInt32 := do
  let recheck := args.contains "--recheck"
  let wanted := (args.filter (· != "--recheck")).map String.toName
  if wanted.isEmpty then
    IO.eprintln "lake env lean --run Report.lean [--recheck] MODULE..."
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
  let mut lines : Std.HashMap Name Nat := {}
  for module in env.header.moduleNames, data in env.header.moduleData do
    unless mine.contains module do continue
    for name in data.constNames do
      unless isWritten name do continue
      let (ranges, _) ← (MetaM.run' (findDeclarationRangesCore? name)).toIO context { env }
      if let some found := ranges then lines := lines.insert name found.range.pos.line
  let isLocalName := fun (name : Name) => match env.getModuleIdxFor? name with
    | some at_ => mine.contains env.header.moduleNames[at_.toNat]!
    | none => false
  let mut state : Found := {}
  let mut count := 0
  for module in env.header.moduleNames, data in env.header.moduleData do
    unless mine.contains module do continue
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
  if recheck then
    let mut outside : Std.HashSet Name := {}
    for module in env.header.moduleNames, data in env.header.moduleData do
      if mine.contains module then
        for one in data.imports do unless mine.contains one.module do outside := outside.insert one.module
    let mut checked := (← importModules (outside.toArray.map fun module => { module }) {}).toKernelEnv
    for module in env.header.moduleNames, data in env.header.moduleData do
      unless mine.contains module do continue
      let mut news := {}
      for name in data.constNames, info in data.constants do news := news.insert name info
      try checked ← checked.replay news
      catch problem => refused := refused.push s!"{module}: {problem}"
  IO.println (Json.mkObj [("lean", toJson Lean.versionString), ("local_modules", names modules), ("declarations", toJson count),
    ("trusted_modules", toJson (env.header.moduleNames.size - modules.size)),
    ("rechecked_by_the_kernel", toJson (recheck && refused.isEmpty)), ("refused", toJson refused)]).compress
  return if refused.isEmpty then 0 else 1
