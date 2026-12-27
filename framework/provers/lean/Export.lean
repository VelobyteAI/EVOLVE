import Lean
open Lean

structure Written where
  names : Std.HashMap Name Nat := Std.HashMap.ofList [(.anonymous, 0)]
  levels : Std.HashMap Level Nat := Std.HashMap.ofList [(.zero, 0)]
  terms : Std.HashMap Expr Nat := {}

abbrev Writer := StateT Written IO

def hex (text : String) : String :=
  "x" ++ text.toUTF8.foldl (fun all byte => all ++ String.ofList [Nat.digitChar (byte.toNat / 16), Nat.digitChar (byte.toNat % 16)]) ""

partial def nameOf (name : Name) : Writer Nat := do
  if let some known := (← get).names[name]? then return known
  match name with
  | .anonymous => return 0
  | .str above part => let up ← nameOf above; IO.println s!"n s {up} {hex part}"
  | .num above part => let up ← nameOf above; IO.println s!"n n {up} {part}"
  let mine := (← get).names.size
  modify fun all => { all with names := all.names.insert name mine }
  return mine

partial def levelOf (level : Level) : Writer Nat := do
  if let some known := (← get).levels[level]? then return known
  match level with
  | .zero => return 0
  | .succ of => let a ← levelOf of; IO.println s!"u s {a}"
  | .max a b => let a ← levelOf a; let b ← levelOf b; IO.println s!"u m {a} {b}"
  | .imax a b => let a ← levelOf a; let b ← levelOf b; IO.println s!"u i {a} {b}"
  | .param name => let a ← nameOf name; IO.println s!"u p {a}"
  | .mvar _ => throw (IO.userError "an open level")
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
  | .bvar at_ => IO.println s!"e v {at_}"
  | .sort level => let a ← levelOf level; IO.println s!"e s {a}"
  | .const name levels => let a ← nameOf name; let all ← levels.mapM levelOf; IO.println s!"e c {a}{row all}"
  | .app f a => let f ← termOf f; let a ← termOf a; IO.println s!"e a {f} {a}"
  | .lam name type body kind => let n ← nameOf name; let t ← termOf type; let b ← termOf body; IO.println s!"e l {bindingOf kind} {n} {t} {b}"
  | .forallE name type body kind => let n ← nameOf name; let t ← termOf type; let b ← termOf body; IO.println s!"e p {bindingOf kind} {n} {t} {b}"
  | .letE name type value body _ => let n ← nameOf name; let t ← termOf type; let v ← termOf value; let b ← termOf body; IO.println s!"e z {n} {t} {v} {b}"
  | .lit (.natVal n) => IO.println s!"e n {n}"
  | .lit (.strVal text) => IO.println s!"e t {hex text}"
  | .proj name at_ of => let n ← nameOf name; let o ← termOf of; IO.println s!"e j {n} {at_} {o}"
  | _ => throw (IO.userError "an open term")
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
  | .axiomInfo _ => IO.println s!"a {name} {type}{row levels}"
  | .thmInfo of => let value ← termOf of.value; IO.println s!"t {name} {type} {value}{row levels}"
  | .opaqueInfo of => let value ← termOf of.value; IO.println s!"o {name} {type} {value}{row levels}"
  | .defnInfo of =>
    let value ← termOf of.value
    let hints := match of.hints with | .opaque => "o" | .abbrev => "a" | .regular height => s!"{height}"
    IO.println s!"d {hints} {name} {type} {value}{row levels}"
  | .inductInfo of =>
    let all ← of.all.mapM nameOf
    let ctors ← of.ctors.mapM nameOf
    IO.println s!"i {name} {type} {of.numParams} {of.numIndices} {of.numNested} {flag of.isRec} {flag of.isReflexive} {all.length} {ctors.length}{row all}{row ctors}{row levels}"
  | .ctorInfo of => let induct ← nameOf of.induct; IO.println s!"c {name} {type} {induct} {of.cidx} {of.numParams} {of.numFields}{row levels}"
  | .recInfo _ | .quotInfo _ => return

unsafe def main (args : List String) : IO UInt32 := do
  let [file] := args | return 2
  let (data, _) ← readModuleData file
  let write : Writer Unit := do
    for one in data.imports do let name ← nameOf one.module; IO.println s!"m {name}"
    for info in data.constants do constant info
  let _ ← write.run {}
  return 0
