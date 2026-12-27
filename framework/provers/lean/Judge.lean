import Lean
import Lean.Replay
open Lean Meta

inductive Form where
  | atom (word : String)
  | list (parts : List Form)
  deriving Inhabited, Repr

def tokens (text : String) : List String :=
  let step := fun (acc : List String × String) (c : Char) =>
    let close := fun (done : List String) (word : String) => if word.isEmpty then done else word :: done
    if c == '(' || c == ')' then (c.toString :: close acc.1 acc.2, "")
    else if c.isWhitespace then (close acc.1 acc.2, "")
    else (acc.1, acc.2.push c)
  let (done, last) := text.foldl step ([], "")
  (if last.isEmpty then done else last :: done).reverse

def parse (words : List String) : Except String Form := do
  let mut stack : List (List Form) := [[]]
  for word in words do
    if word == "(" then stack := [] :: stack
    else if word == ")" then
      match stack with
      | inner :: outer :: rest => stack := (Form.list inner.reverse :: outer) :: rest
      | _ => throw "a parenthesis is closed that was not opened"
    else match stack with
      | inner :: rest => stack := (Form.atom word :: inner) :: rest
      | [] => throw "empty"
  match stack with
  | [[one]] => return one
  | _ => throw "not one form"

def nat := mkConst ``Nat

def natDiv (a b : Expr) : Expr := mkApp6 (mkConst ``HDiv.hDiv [Level.zero, Level.zero, Level.zero]) nat nat nat (mkApp2 (mkConst ``instHDiv [Level.zero]) nat (mkConst ``Nat.instDiv)) a b

def natMod (a b : Expr) : Expr := mkApp6 (mkConst ``HMod.hMod [Level.zero, Level.zero, Level.zero]) nat nat nat (mkApp2 (mkConst ``instHMod [Level.zero]) nat (mkConst ``Nat.instMod)) a b

def mkNatLT (a b : Expr) : Expr := mkApp4 (mkConst ``LT.lt [Level.zero]) nat (mkConst ``instLTNat) a b

def digits? (word : String) : Option Nat :=
  if !word.isEmpty && word.all (fun c => '0' ≤ c && c ≤ '9') then word.toNat? else none

def isPlain (word : String) : Bool :=
  !word.isEmpty && !word.front.isDigit && word.all fun c => c.isAlphanum && c.toNat < 128 || c == '_'

def ownWords : List String :=
  ["Nat", "Bytes", "Prop", "Type", "fn", "same", "le", "lt", "add", "mul", "sub", "div", "mod", "not", "Held", "Ghost"]

abbrev Scope := List (String × Expr)

partial def asType (home : String) (scope : Scope) : Form → MetaM Expr
  | .atom "Nat" => return nat
  | .atom "Bytes" => mkAppM ``List #[nat]
  | .atom "Prop" => return mkSort .zero
  | .atom "Type" => return mkSort (.succ .zero)
  | .list [.atom "fn", a, b] => do mkArrow (← asType home scope a) (← asType home scope b)
  | other => asTerm home scope other
where
  asTerm (home : String) (scope : Scope) : Form → MetaM Expr
    | .atom word => do
      if let some value := scope.lookup word then return value
      if let some number := digits? word then return mkNatLit number
      match word with
      | "Nat" | "Bytes" | "Prop" | "Type" => asType home scope (.atom word)
      | "add" => return mkConst ``Nat.add | "mul" => return mkConst ``Nat.mul | "sub" => return mkConst ``Nat.sub
      | "div" => return mkConst ``Nat.div | "mod" => return mkConst ``Nat.mod
      | "le" => return mkConst ``Nat.le | "lt" => return mkConst ``Nat.lt | "not" => return mkConst ``Not
      | _ =>
        let name := match word.splitOn "." with
          | [package, local_] => Name.mkSimple package |>.str local_
          | _ => Name.mkSimple home |>.str word
        unless (← getEnv).contains name do throwError "nothing is called {name}"
        mkConstWithLevelParams name
    | .list [.atom "same", a, b] => do mkEq (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "fn", a, b] => asType home scope (.list [.atom "fn", a, b])
    | .list [.atom "add", a, b] => return mkNatAdd (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "mul", a, b] => return mkNatMul (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "sub", a, b] => return mkNatSub (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "div", a, b] => return natDiv (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "mod", a, b] => return natMod (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "le", a, b] => return mkNatLE (← asTerm home scope a) (← asTerm home scope b)
    | .list [.atom "lt", a, b] => return mkNatLT (← asTerm home scope a) (← asTerm home scope b)
    | .list (head :: rest) => do return mkAppN (← asTerm home scope head) (← rest.toArray.mapM (asTerm home scope))
    | .list [] => throwError "an empty form"

partial def under {α} (home : String) (binders : List Form) (scope : Scope) (seen : Array Expr)
    (k : Scope → Array Expr → MetaM α) : MetaM α :=
  match binders with
  | [] => k scope seen
  | .list [.atom name, sort] :: rest => do
    unless isPlain name && !ownWords.contains name do throwError "{name} cannot name a value"
    withLocalDeclD (Name.mkSimple name) (← asType home scope sort) fun value =>
      under home rest ((name, value) :: scope) (seen.push value) k
  | _ => throwError "a binder is a name and a sort"

def conjunction : List Expr → MetaM Expr
  | [] => return mkConst ``True
  | [one] => return one
  | one :: rest => return mkAnd one (← conjunction rest)

def statement (home : String) (binders premises conclusions : List Form) : MetaM Expr :=
  under home binders [] #[] fun scope values => do
    let ends ← conjunction (← conclusions.mapM (asType.asTerm home scope))
    let whole ← premises.reverse.foldlM (fun below premise => do mkArrow (← asType.asTerm home scope premise) below) ends
    mkForallFVars values whole

def declared (home : String) : Form → MetaM (Option (String × Expr))
  | .list [.atom "mean", .atom name, .list binders, sort] => do
    let type ← under home binders [] #[] fun scope values => do mkForallFVars values (← asType home scope sort)
    return some (name, type)
  | .list [.atom "know", .atom name, .list binders, .list premises, .list conclusions] => do
    return some (name, ← statement home binders premises conclusions)
  | .list (.atom "use" :: _) => return none
  | .list (.atom "in" :: _) => return none
  | .list (.atom kind :: _) => throwError "Lean packages have no `{kind}` yet"
  | _ => throwError "not a declaration"

def isOnSide (base : Environment) (name : Name) : ConstantInfo → Bool
  | .thmInfo _ => isMade name && isUnder name.getPrefix
  | _ => false
where
  isNumbered (start last : String) : Bool :=
    match last.splitOn start with
    | [_, rest] => (digits? rest).isSome
    | _ => false
  isMade : Name → Bool
    | .str above last => ["eq_def", "eq_unfold", "congr_simp", "induct", "induct_unfolding", "mutual_induct", "fun_cases", "fun_cases_unfolding"].contains last
      || isNumbered "eq_" last || isNumbered "hcongr_" last || isInMatch above
    | _ => false
  isInMatch : Name → Bool
    | .str above last => (last.startsWith "match_" && isNumbered "match_" last) || isInMatch above
    | _ => false
  isUnder : Name → Bool
    | .anonymous => false
    | .str above part => base.contains (.str above part) || isUnder above
    | .num above _ => isUnder above

def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

def judge (home : String) (form : Form) : MetaM Unit := do
  let .list (.atom "package" :: .atom named :: parts) := form | throwError "not a package"
  unless named == home do throwError "the package says that it is {named}"
  for part in parts do
    if let some (name, type) ← declared home part then
      let full := Name.mkSimple home |>.str name
      let some info := (← getEnv).find? full | throwError "{full} is declared and not there"
      unless info.levelParams.isEmpty do throwError "{full} speaks of universes"
      let isKnow := match part with | .list (.atom "know" :: _) => true | _ => false
      let check := Declaration.thmDecl { name := full.str "asked", levelParams := [], type, value := mkConst full }
      let ask := Declaration.defnDecl { name := full.str "asked", levelParams := [], type, value := mkConst full, hints := .opaque, safety := .safe }
      match (← getEnv).addDeclCore 0 10000 (if isKnow then check else ask) none with
      | .ok _ => pure ()
      | .error _ => throwError "{full} is not what the package declares, which is {← ppExpr type}"
      let axioms ← collectAxioms full
      for one in axioms do unless allowed.contains one do throwError "{full} rests on the axiom {one}"
  IO.println s!"(verified {home})"

structure Tongue where
  home : String
  packages : List String
  values : Std.HashMap Name Expr
  short : List (Expr × String)

partial def flat (values : Std.HashMap Name Expr) (e : Expr) : Expr :=
  e.replace fun
    | .const name _ => (values.get? name).map (flat values)
    | .mdata _ inner => some (flat values inner)
    | _ => none

def Tongue.nameOf (tongue : Tongue) (e : Expr) : Option String :=
  tongue.short.lookup (flat tongue.values e)

def operators : List (Name × String) :=
  [(``HAdd.hAdd, "add"), (``HSub.hSub, "sub"), (``HMul.hMul, "mul"), (``HDiv.hDiv, "div"), (``HMod.hMod, "mod")]

partial def written (tongue : Tongue) (names : List (FVarId × String)) (e : Expr) : OptionT MetaM String := do
  let e := e.consumeMData
  OptionT.mk do
    match ← OptionT.run (spelled e) with
    | some words => return some words
    | none => shortened e
where
  shortened (e : Expr) : MetaM (Option String) := do
    let arguments := e.getAppArgs
    for left in [0:arguments.size + 1] do
      let taken := arguments.size - left
      if let some name := tongue.nameOf (mkAppN e.getAppFn (arguments.extract 0 taken)) then
        let mut words := [name]
        for argument in arguments.extract taken arguments.size do
          let some more ← (written tongue names argument).run | return none
          words := words ++ [more]
        return some (if words.length == 1 then name else s!"({" ".intercalate words})")
    return none
  spelled (e : Expr) : OptionT MetaM String := do
  let both := fun (word : String) (a b : Expr) => return s!"({word} {← written tongue names a} {← written tongue names b})"
  match e.getAppFnArgs with
  | (``Nat, #[]) => return "Nat"
  | (``List, #[.const ``Nat _]) => return "Bytes"
  | (``Eq, #[_, a, b]) => both "same" a b
  | (``LE.le, #[.const ``Nat _, _, a, b]) => both "le" a b
  | (``LT.lt, #[.const ``Nat _, _, a, b]) => both "lt" a b
  | (``GE.ge, #[.const ``Nat _, _, a, b]) => both "le" b a
  | (``GT.gt, #[.const ``Nat _, _, a, b]) => both "lt" b a
  | (``Not, #[a]) => return s!"(not {← written tongue names a})"
  | (``OfNat.ofNat, #[.const ``Nat _, .lit (.natVal n), _]) => return toString n
  | (operator, #[.const ``Nat _, .const ``Nat _, .const ``Nat _, _, a, b]) =>
    match operators.lookup operator with
    | some word => both word a b
    | none => failure
  | _ =>
    match e with
    | .lit (.natVal n) => return toString n
    | .sort .zero => return "Prop"
    | .sort (.succ .zero) => return "Type"
    | .fvar id => OptionT.mk (pure (names.lookup id))
    | .const (.str (.str .anonymous package) name) [] =>
      guard (isPlain name && tongue.packages.contains package)
      return if package == tongue.home then name else s!"{package}.{name}"
    | .forallE _ a b _ =>
      guard !b.hasLooseBVars
      return s!"(fn {← written tongue names a} {← written tongue names b})"
    | .app .. =>
      let parts ← (e.getAppFn :: e.getAppArgs.toList).mapM (written tongue names)
      return s!"({" ".intercalate parts})"
    | _ => failure

partial def conclusionsOf (tongue : Tongue) (names : List (FVarId × String)) (e : Expr) : OptionT MetaM (List String) := do
  match e.consumeMData.getAppFnArgs with
  | (``And, #[a, b]) => return (← written tongue names a) :: (← conclusionsOf tongue names b)
  | _ => return [← written tongue names e]

partial def lineOf (tongue : Tongue) (name : String) (isKnow : Bool) (names : List (FVarId × String)) (binders premises : List String) (type : Expr) :
    OptionT MetaM String := do
  match type.consumeMData with
  | .forallE wanted a b _ =>
    if isKnow && (← isProp a) then
      guard !b.hasLooseBVars
      return ← lineOf tongue name isKnow names binders (premises ++ [← written tongue names a]) b
    if isKnow || b.hasLooseBVars then
      guard premises.isEmpty
      let first := if isPlain wanted.eraseMacroScopes.toString && !ownWords.contains wanted.eraseMacroScopes.toString then wanted.eraseMacroScopes.toString else "x"
      let taken := names.map (·.2)
      let mine := if taken.contains first then s!"{first}_{taken.length + 1}" else first
      let sort ← written tongue names a
      let id ← mkFreshFVarId
      let inner : OptionT MetaM String := lineOf tongue name isKnow ((id, mine) :: names) (binders ++ [s!"({mine} {sort})"]) premises (b.instantiate1 (.fvar id))
      return ← OptionT.mk (withLCtx ((← getLCtx).mkLocalDecl id wanted a) (← getLocalInstances) inner.run)
    return s!"  (mean {name} ({" ".intercalate binders}) {← written tongue names type})"
  | _ =>
    if isKnow then return s!"  (know {name} ({" ".intercalate binders}) ({" ".intercalate premises}) ({" ".intercalate (← conclusionsOf tongue names type)}))"
    return s!"  (mean {name} ({" ".intercalate binders}) {← written tongue names type})"

/-- An `abbrev` with no parameters is a short name: where its value stands in a statement, the name can stand. -/
def tongueOf (home : String) (packages : List String) (infos : List ConstantInfo) : Tongue :=
  let found := infos.filterMap fun info => match info with
    | .defnInfo { name := .str (.str .anonymous package) name, value, hints := .abbrev, levelParams := [], .. } =>
      if packages.contains package && isPlain name then some ((Name.mkSimple package).str name, value, if package == home then name else s!"{package}.{name}") else none
    | _ => none
  let values := Std.HashMap.ofList (found.map fun (name, value, _) => (name, value))
  { home, packages, values, short := found.map fun (_, value, name) => (flat values value, name) }

def unnamed (packages : List String) (type : Expr) : List Name :=
  let known := [``Nat, ``List, ``Eq, ``LE.le, ``LT.lt, ``GE.ge, ``GT.gt, ``Not, ``And, ``OfNat.ofNat, ``instOfNatNat, ``instLENat, ``instLTNat,
    ``instHAdd, ``instHSub, ``instHMul, ``instHDiv, ``Nat.instDiv, ``instHMod, ``Nat.instMod, ``instAddNat, ``instSubNat, ``instMulNat] ++ operators.map (·.1)
  type.getUsedConstants.toList.filter fun name => !known.contains name && !(match name with | .str (.str .anonymous package) part => packages.contains package && isPlain part | _ => false)

def declare (home : String) (used : List String) (tongue : Tongue) (infos : Array ConstantInfo) : MetaM Unit := do
  let mut lines := #[]
  for info in infos do
    let .str (.str .anonymous root) name := info.name | continue
    unless root == home && isPlain name do continue
    let isKnow := match info with | .thmInfo _ => true | _ => false
    match info with
    | .thmInfo _ | .defnInfo _ | .inductInfo _ | .opaqueInfo _ => pure ()
    | _ => continue
    let line ← if info.levelParams.isEmpty then (lineOf tongue name isKnow [] [] [] info.type).run else pure none
    match line with
    | some line => lines := lines.push (isKnow, name, line)
    | none =>
      let names := unnamed (home :: used) info.type
      let why := if names.isEmpty then "its form" else ", ".intercalate (names.map toString)
      IO.eprintln s!"(not declared {name}, which speaks of what no package names: {why})"
  let sorted := lines.qsort fun a b => a.2.1 < b.2.1
  let ordered := (sorted.filter (!·.1)) ++ (sorted.filter (·.1))
  IO.println s!"(package {home}\n  (in lean)\n  (use{String.join (used.map (" " ++ ·))})\n{"\n".intercalate (ordered.toList.map (·.2.2))})"

structure Text where
  names : Array Name := #[.anonymous]
  levels : Array Level := #[.zero]
  terms : Array Expr := #[]
  imports : Array Name := #[]
  constants : Array ConstantInfo := #[]

def unhex (word : String) : Except String String := do
  let digit := fun (c : Char) => if c.isDigit then some (c.toNat - 48) else if 'a' ≤ c && c ≤ 'f' then some (c.toNat - 87) else none
  let 'x' :: digits := word.toList | throw "not a text"
  let mut bytes := ByteArray.empty
  let mut rest := digits
  while !rest.isEmpty do
    let a :: b :: more := rest | throw "half a byte"
    let (some a, some b) := (digit a, digit b) | throw "not a byte"
    bytes := bytes.push (a * 16 + b).toUInt8
    rest := more
  match String.fromUTF8? bytes with
  | some text => return text
  | none => throw "not UTF-8"

def number (word : String) : Except String Nat :=
  match digits? word with
  | some n => .ok n
  | none => .error s!"not a number: {word}"

def pick {α : Type} (among : Array α) (word : String) : Except String α := do
  match among[← number word]? with
  | some it => return it
  | none => throw s!"nothing has the number {word}"

def Text.line (text : Text) (line : String) : Except String Text := do
  let nat := number
  let name := fun (word : String) => pick text.names word
  let level := fun (word : String) => pick text.levels word
  let term := fun (word : String) => pick text.terms word
  let kind := fun (word : String) => match word with
    | "d" => pure BinderInfo.default | "i" => pure .implicit | "s" => pure .strictImplicit | "c" => pure .instImplicit | _ => throw "not a binder"
  let addName := fun (it : Name) => { text with names := text.names.push it }
  let addLevel := fun (it : Level) => { text with levels := text.levels.push it }
  let addTerm := fun (it : Expr) => { text with terms := text.terms.push it }
  let add := fun (it : ConstantInfo) => { text with constants := text.constants.push it }
  match line.splitOn " " with
  | ["m", a] => return { text with imports := text.imports.push (← name a) }
  | ["n", "s", up, part] => return addName (.str (← name up) (← unhex part))
  | ["n", "n", up, part] => return addName (.num (← name up) (← nat part))
  | ["u", "s", a] => return addLevel (.succ (← level a))
  | ["u", "m", a, b] => return addLevel (.max (← level a) (← level b))
  | ["u", "i", a, b] => return addLevel (.imax (← level a) (← level b))
  | ["u", "p", a] => return addLevel (.param (← name a))
  | ["e", "v", a] => return addTerm (.bvar (← nat a))
  | ["e", "s", a] => return addTerm (.sort (← level a))
  | "e" :: "c" :: a :: levels => return addTerm (.const (← name a) (← levels.mapM level))
  | ["e", "a", f, a] => return addTerm (.app (← term f) (← term a))
  | ["e", "l", k, n, t, b] => return addTerm (.lam (← name n) (← term t) (← term b) (← kind k))
  | ["e", "p", k, n, t, b] => return addTerm (.forallE (← name n) (← term t) (← term b) (← kind k))
  | ["e", "z", n, t, v, b] => return addTerm (.letE (← name n) (← term t) (← term v) (← term b) false)
  | ["e", "n", a] => return addTerm (.lit (.natVal (← nat a)))
  | ["e", "t", a] => return addTerm (.lit (.strVal (← unhex a)))
  | ["e", "j", n, at_, o] => return addTerm (.proj (← name n) (← nat at_) (← term o))
  | "a" :: n :: t :: params => return add (.axiomInfo { name := ← name n, type := ← term t, levelParams := ← params.mapM name, isUnsafe := false })
  | "t" :: n :: t :: v :: params => return add (.thmInfo { name := ← name n, type := ← term t, value := ← term v, levelParams := ← params.mapM name })
  | "o" :: n :: t :: v :: params =>
    return add (.opaqueInfo { name := ← name n, type := ← term t, value := ← term v, levelParams := ← params.mapM name, isUnsafe := false })
  | "d" :: h :: n :: t :: v :: params =>
    let hints ← match h with
      | "o" => pure ReducibilityHints.opaque
      | "a" => pure ReducibilityHints.abbrev
      | _ => ReducibilityHints.regular <$> (·.toUInt32) <$> nat h
    return add (.defnInfo { name := ← name n, type := ← term t, value := ← term v, levelParams := ← params.mapM name, hints, safety := .safe })
  | "i" :: n :: t :: params_ :: indices :: nested :: isRec :: isReflexive :: many :: ctors :: rest =>
    let many ← nat many
    let ctors ← nat ctors
    unless many + ctors ≤ rest.length do throw "an inductive type is cut short"
    return add (.inductInfo {
      name := ← name n, type := ← term t, numParams := ← nat params_, numIndices := ← nat indices, numNested := ← nat nested,
      isRec := isRec == "1", isReflexive := isReflexive == "1", isUnsafe := false, all := ← (rest.take many).mapM name,
      ctors := ← ((rest.drop many).take ctors).mapM name, levelParams := ← (rest.drop (many + ctors)).mapM name })
  | "c" :: n :: t :: induct :: cidx :: params_ :: fields :: params =>
    return add (.ctorInfo {
      name := ← name n, type := ← term t, induct := ← name induct, cidx := ← nat cidx, numParams := ← nat params_, numFields := ← nat fields,
      levelParams := ← params.mapM name, isUnsafe := false })
  | _ => throw s!"not a line of a package: {line.take 80}"

def readText (home : String) : IO Text := do
  let mut text : Text := {}
  for line in (← IO.FS.readFile s!"{home}.text").splitOn "\n" do
    unless line.isEmpty do
      match text.line line with
      | .ok next => text := next
      | .error problem => throw (IO.userError s!"{home}: {problem}")
  return text

def replayed (env : Kernel.Environment) (text : Text) : IO Kernel.Environment :=
  env.replay (Std.HashMap.ofList (text.constants.toList.map fun info => (info.name, info)))

structure Bench where
  env : Kernel.Environment
  texts : Std.HashMap String Text := {}

def packageOf : Name → Option String
  | .str `Evolve package => some package
  | _ => none

def rootOf (name : Name) : Name :=
  ((privateToUserName? name).getD name).getRoot

def Bench.take (bench : Bench) (isLake : Bool) (text : Text) (home file : String) (used : List String) : IO Bench := do
  let refuse := fun {α : Type} (why : String) => (throw (IO.userError why) : IO α)
  let next := fun env => { env, texts := bench.texts.insert home text : Bench }
  if file == "=" then return next (← replayed bench.env text)
  let mine := (`Evolve).str home
  for one in used do unless bench.texts.contains one do refuse s!"{one} is not there for {home}"
  for one in text.imports do
    let isKnown := match packageOf one with | some package => used.contains package | none => one == `Init || isLake && one.getRoot != `Evolve
    unless isKnown do refuse s!"{home} imports {one}, which it does not declare to use"
  let known := Environment.ofKernelEnv bench.env
  for info in text.constants do
    let name := info.name
    let shown := (privateToUserName? name).getD name
    let isPrivate := privatePrefix? name == some (.num (`_private ++ mine) 0)
    unless isPrivate || shown.getRoot == Name.mkSimple home || isOnSide known shown info do refuse s!"{name} is declared outside of {home}"
    for one in info.getUsedConstantsAsSet do
      let root := (rootOf one).toString
      if root != home && bench.texts.contains root && !used.contains root then refuse s!"{home} speaks of {one}, which it does not declare to use"
  let env ← try replayed bench.env text catch e => refuse s!"the kernel refuses {home}: {e}"
  let direct := text.imports.toList.filterMap packageOf
  let shared := direct.flatMap fun one => ((bench.texts.get? one).getD {}).constants.toList
  let run ← if file == "-" then
      pure (declare home direct (tongueOf home (home :: direct) (text.constants.toList ++ shared)) (text.constants.filter fun info => !isPrivateName info.name))
    else match parse (tokens (← IO.FS.readFile file)) with
      | .ok form => pure (judge home form)
      | .error problem => refuse s!"{home}: {problem}"
  let _ ← run.toIO { fileName := file, fileMap := default } { env := .ofKernelEnv env }
  return next env

def main (args : List String) : IO UInt32 := do
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  let mut steps := []
  for line in (← IO.FS.readFile "plan").splitOn "\n" do
    if let home :: file :: used := line.splitOn " " then steps := (home, file, used, ← readText home) :: steps
  let outside := (steps.toArray.flatMap fun (_, _, _, text) => text.imports).filter fun module => (packageOf module).isNone
  let mut bench : Bench := { env := (← importModules ((#[`Init] ++ outside.filter (args.contains "--lake" || · == `Init)).map fun module => { module }) {}).toKernelEnv }
  for (home, file, used, text) in steps.reverse do
    try bench ← bench.take (args.contains "--lake") text home file used
    catch e => IO.eprintln s!"{e}"; return 1
  return 0
