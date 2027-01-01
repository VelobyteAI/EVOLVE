import Lean
open Lean

structure Written where
  names : Std.HashMap Name Nat := Std.HashMap.ofList [(.anonymous, 0)]
  levels : Std.HashMap Level Nat := Std.HashMap.ofList [(.zero, 0)]
  terms : Std.HashMap Expr Nat := {}
  out : ByteArray := .empty

abbrev Writer := StateT Written (Except String)

def say (line : String) : Writer Unit :=
  modify fun all => { all with out := (all.out ++ line.toUTF8).push 10 }

/-- Nearly every line of a long proof is one of these. -/
def sayApplied (f a : Nat) : Writer Unit :=
  modify fun all => { all with out := (((all.out ++ "e a ".toUTF8) ++ (toString f).toUTF8).push 32 ++ (toString a).toUTF8).push 10 }

def hex (text : String) : String :=
  "x" ++ text.toUTF8.foldl (fun all byte => (all.push (Nat.digitChar (byte.toNat / 16))).push (Nat.digitChar (byte.toNat % 16))) ""

partial def nameOf (name : Name) : Writer Nat := do
  if let some known := (← get).names[name]? then return known
  match name with
  | .anonymous => return 0
  | .str above part => let up ← nameOf above; say s!"n s {up} {hex part}"
  | .num above part => let up ← nameOf above; say s!"n n {up} {part}"
  let mine := (← get).names.size
  modify fun all => { all with names := all.names.insert name mine }
  return mine

partial def levelOf (level : Level) : Writer Nat := do
  if let some known := (← get).levels[level]? then return known
  match level with
  | .zero => return 0
  | .succ of => let a ← levelOf of; say s!"u s {a}"
  | .max a b => let a ← levelOf a; let b ← levelOf b; say s!"u m {a} {b}"
  | .imax a b => let a ← levelOf a; let b ← levelOf b; say s!"u i {a} {b}"
  | .param name => let a ← nameOf name; say s!"u p {a}"
  | .mvar _ => throw "an open level"
  let mine := (← get).levels.size
  modify fun all => { all with levels := all.levels.insert level mine }
  return mine

def bindingOf : BinderInfo → String
  | .default => "d" | .implicit => "i" | .strictImplicit => "s" | .instImplicit => "c"

def row (words : List Nat) : String :=
  String.join (words.map fun word => s!" {word}")

partial def termOf (term : Expr) : Writer Nat := do
  if let .mdata _ inner := term then return ← termOf inner
  if let some known := (← get).terms[term]? then return known
  match term with
  | .bvar at_ => say s!"e v {at_}"
  | .sort level => let a ← levelOf level; say s!"e s {a}"
  | .const name levels => let a ← nameOf name; let all ← levels.mapM levelOf; say s!"e c {a}{row all}"
  | .app f a => let f ← termOf f; let a ← termOf a; sayApplied f a
  | .lam name type body kind => let n ← nameOf name; let t ← termOf type; let b ← termOf body; say s!"e l {bindingOf kind} {n} {t} {b}"
  | .forallE name type body kind => let n ← nameOf name; let t ← termOf type; let b ← termOf body; say s!"e p {bindingOf kind} {n} {t} {b}"
  | .letE name type value body _ => let n ← nameOf name; let t ← termOf type; let v ← termOf value; let b ← termOf body; say s!"e z {n} {t} {v} {b}"
  | .lit (.natVal n) => say s!"e n {n}"
  | .lit (.strVal text) => say s!"e t {hex text}"
  | .proj name at_ of => let n ← nameOf name; let o ← termOf of; say s!"e j {n} {at_} {o}"
  | _ => throw "an open term"
  let mine := (← get).terms.size
  modify fun all => { all with terms := all.terms.insert term mine }
  return mine

def flag (yes : Bool) : Nat := if yes then 1 else 0

def constant (info : ConstantInfo) : Writer Unit := do
  if info.isUnsafe || info.isPartial then return
  let name ← nameOf info.name
  let type ← termOf info.type
  let levels ← info.levelParams.mapM nameOf
  match info with
  | .axiomInfo _ => say s!"a {name} {type}{row levels}"
  | .thmInfo of => let value ← termOf of.value; say s!"t {name} {type} {value}{row levels}"
  | .opaqueInfo of => let value ← termOf of.value; say s!"o {name} {type} {value}{row levels}"
  | .defnInfo of =>
    let value ← termOf of.value
    let hints := match of.hints with | .opaque => "o" | .abbrev => "a" | .regular height => s!"{height}"
    say s!"d {hints} {name} {type} {value}{row levels}"
  | .inductInfo of =>
    let all ← of.all.mapM nameOf
    let ctors ← of.ctors.mapM nameOf
    say s!"i {name} {type} {of.numParams} {of.numIndices} {of.numNested} {flag of.isRec} {flag of.isReflexive} {all.length} {ctors.length}{row all}{row ctors}{row levels}"
  | .ctorInfo of => let induct ← nameOf of.induct; say s!"c {name} {type} {induct} {of.cidx} {of.numParams} {of.numFields}{row levels}"
  | .recInfo _ | .quotInfo _ => return

/-- A module's constants, written as the plain text that the judge reads. -/
def textOf (data : ModuleData) : IO ByteArray := do
  let write : Writer Unit := do
    for one in data.imports do let name ← nameOf one.module; say s!"m {name}"
    for info in data.constants do constant info
  let (_, all) ← IO.ofExcept (write.run {})
  return all.out

/-- The answer has a channel of its own, since a proof may print. -/
def answerChannel : IO IO.FS.Stream :=
  return .ofHandle (← IO.FS.Handle.mk "/proc/self/fd/4" .write)

/-- How a copy ends if something was asked of it that its process did not load for. Then it is done in a process of its own. -/
def isNotMine : UInt8 := 3

/-- Lends a copy of this process to each one who asks at the open file `at_`, and never changes itself. So this returns in such a copy only, which has a world of its own
and stands in a folder with the files that came with the question. The process ends if nobody asked for `idle_ms`, and as soon as one of the files that it loaded has changed. -/
@[extern "evolve_lend"] opaque lend (at_ : UInt32) (idle_ms : UInt32) (loaded : @& Array String) : IO Unit

/-- The files of these modules but for those that lie here, since nobody changes those. A newer Lean keeps parts of a module in files beside it, so each place for one is looked at, whether there is a file or not. -/
def filesOf (modules : Array Name) : IO (Array String) := do
  let here := (← IO.currentDir).toString
  let compiled := (← modules.mapM findOLean).filter (!·.toString.startsWith here)
  return compiled.flatMap fun file => #[file.toString, s!"{file}.server", s!"{file}.private", (file.withExtension "ir").toString, (file.withExtension "ir.sig").toString]

/-- The numbers behind a word of the command, if it is there. -/
def numbersAfter (word : String) (args : List String) : Option (UInt32 × UInt32) := do
  let at_ :: idle :: _ := (args.dropWhile (· != word)).drop 1 | none
  return ((← at_.toNat?).toUInt32, (← idle.toNat?).toUInt32)

/-- What a compiled file may note without anything of it running where the file is imported. A notation, a tactic or a start program is read or run there. A note that is not named here counts as one that runs. -/
def quietNotes : List Name :=
  [`Lean.namespacesExt, `Lean.declRangeExt, `Lean.protectedExt, `Lean.docStringExt, `Lean.noncomputableExt, `Lean.structureExt, `Lean.projectionFnInfoExt, `Lean.auxRecExt, `Lean.noConfusionExt, `recExt,
   `reducibilityCore, `Lean.defeqAttr, `Lean.backwardDefeqAttr, `Lean.deprecatedModuleExt, `Lean.modPkgExt, `Lean.extraModUses, `Lean.exportedAxiomsExt, `Batteries.Tactic.Lint.batteriesLinterExt,
   `Lean.Meta.instanceExtension, `Lean.Meta.instanceExtension.moduleSummary, `Lean.Meta.simpExtension, `Lean.Meta.simpExtension.moduleSummary, `Lean.Meta.completionBlackListExt,
   `Lean.Meta.structuralRecArgPosExt, `Lean.Meta.Match.Extension.extension, `Lean.Meta.Grind.grindExt, `Lean.Elab.Structural.eqnInfoExt, `Lean.IR.declMapExt, `Lean.IR.UnreachableBranches.functionSummariesExt,
   `Lean.Compiler.specExtension, `Lean.Compiler.inlineAttrs, `Lean.Compiler.LCNF.baseExt, `Lean.Compiler.LCNF.monoExt, `Lean.Compiler.LCNF.impureSigExt, `Lean.Compiler.LCNF.monoTypeExt,
   `Lean.Compiler.LCNF.impureTypeExt, `Lean.Compiler.LCNF.ctorLayoutExt, `Lean.Compiler.LCNF.trivialStructureInfoExt, `Lean.Compiler.LCNF.impureTrivialStructureInfoExt,
   `Lean.Compiler.LCNF.UnreachableBranches.functionSummariesExt]

def isQuiet (compiled : System.FilePath) : IO Bool := do
  let (data, _) ← readModuleData compiled
  return data.entries.all fun (name, notes) => notes.isEmpty || quietNotes.contains ((privateToUserName? name).getD name)

def isStray (own : NameSet) : ConstantInfo → Bool
  | .recInfo it => !own.contains it.name.getPrefix
  | .quotInfo _ => true
  | _ => false

/-- Whether a compiled file holds the constants that the text beside it gives, term for term. Other packages are compiled with that file, and the judge reads the text only.
The text leaves out what Lean makes out of an inductive type, and what is unsafe or partial. The first has to belong to a type of this file. The second can't stand in any proof. -/
def isAsWritten (compiled text : System.FilePath) : IO Bool := do
  let (data, _) ← readModuleData compiled
  let own := data.constants.foldl (init := ({} : NameSet)) fun own info => match info with | .inductInfo it => own.insert it.name | _ => own
  return !data.constants.any (isStray own) && (← textOf data).data == (← IO.FS.readBinFile text).data

/-- Gives out parts with the size of each before them, since what comes out of the sandbox is read by nobody before it is cut. -/
def giveParts (out : IO.FS.Stream) (parts : List ByteArray) : IO Unit := do
  out.putStr s!"evolve{String.join (parts.map fun part => s!" {part.size}")}\n"
  for part in parts do out.write part
  out.flush
