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

/-- A form is made of the signs that every reader of it, here and elsewhere, takes for the same. -/
def signOutside (text : String) : Option Char :=
  text.toList.find? fun c => !(c.isAlphanum && c.toNat < 128 || c == '_' || c == '.' || c == '(' || c == ')' || c == ' ' || c == '\n')

def nat := mkConst ``Nat

def natDiv (a b : Expr) : Expr := mkApp6 (mkConst ``HDiv.hDiv [Level.zero, Level.zero, Level.zero]) nat nat nat (mkApp2 (mkConst ``instHDiv [Level.zero]) nat (mkConst ``Nat.instDiv)) a b

def natMod (a b : Expr) : Expr := mkApp6 (mkConst ``HMod.hMod [Level.zero, Level.zero, Level.zero]) nat nat nat (mkApp2 (mkConst ``instHMod [Level.zero]) nat (mkConst ``Nat.instMod)) a b

def mkNatLT (a b : Expr) : Expr := mkApp4 (mkConst ``LT.lt [Level.zero]) nat (mkConst ``instLTNat) a b

def digits? (word : String) : Option Nat :=
  if !word.isEmpty && word.all (fun c => '0' ≤ c && c ≤ '9') && (word == "0" || word.front != '0') then word.toNat? else none

def isPlain (word : String) : Bool :=
  !word.isEmpty && !word.front.isDigit && word.all fun c => c.isAlphanum && c.toNat < 128 || c == '_'

def ownWords : List String :=
  ["Nat", "Bytes", "Prop", "Type", "fn", "same", "le", "lt", "add", "mul", "sub", "div", "mod", "not", "Held", "Ghost"]

abbrev Scope := List (String × Expr)

def byKernel (said : Except Kernel.Exception Expr) : MetaM Expr :=
  match said with
  | .ok it => return it
  | .error problem => throwKernelException problem

def equal (a b : Expr) : MetaM Expr := do
  let (env, context) := (← getEnv, ← getLCtx)
  let type ← byKernel (Kernel.check env context a)
  let .sort level ← byKernel (Kernel.whnf env context (← byKernel (Kernel.check env context type))) | throwError "same compares what has no type"
  return mkApp3 (mkConst ``Eq [level]) type a b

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
        let some info := (← getEnv).toKernelEnv.find? name | throwError "nothing is called {name}"
        return mkConst name (info.levelParams.map mkLevelParam)
    | .list [.atom "same", a, b] => do equal (← asTerm home scope a) (← asTerm home scope b)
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
    unless isPlain name && !ownWords.contains name && (scope.lookup name).isNone do throwError "{name} cannot name a value"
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

def isOnSide (base : Kernel.Environment) (name : Name) : ConstantInfo → Bool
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
    | .str above part => (base.find? (.str above part)).isSome || isUnder above
    | .num above _ => isUnder above

def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

def added (env : Kernel.Environment) (decl : Declaration) : Except Kernel.Exception Kernel.Environment :=
  env.addDecl (maxRecDepth.set (maxHeartbeats.set {} 0) 10000) decl

def restsOnAllowed (name : Name) : CoreM Unit := do
  for one in ← collectAxioms name do unless allowed.contains one do throwError "{name} rests on the axiom {one}"

def holdsByItself (env : Kernel.Environment) (proved : TheoremVal) : CoreM Unit := do
  let own := proved.name.str "by_itself"
  match added env (.thmDecl { proved with name := own, all := [own] }) with
  | .ok env => setEnv (.ofKernelEnv env); restsOnAllowed own
  | .error _ => throwError "the proof that comes with {proved.name} does not hold"

/-- Lean gives a definition whose value needs a proof a numbered theorem for each, as `110 : ℝ` needs that 110 is at least 2. Such a theorem adds no meaning, and the kernel checks it like any other. -/
def isProofWithin (definitions : List Name) : ConstantInfo → Bool
  | .thmInfo { name := .str above last, .. } => definitions.contains above && last.startsWith "_proof_" && last.length > 7 && (last.drop 7).all Char.isDigit
  | _ => false

/-- A value with those theorems replaced by their proofs, as it stood before Lean gave them names. -/
def withProofs (within : Std.HashMap Name Expr) (value : Expr) : Expr :=
  value.replace fun one => match one.getAppFn with
    | .const name _ => within[name]?.map fun proof => (proof.beta one.getAppArgs)
    | _ => none

/-- Where definitions are plain, a package that has any holds these and nothing else: `read` is what its text was read as. -/
def requirePlain (home : String) (parts : List Form) (constants : List ConstantInfo) (read : Option String) : MetaM Unit := do
  let meant := parts.filterMap fun part => match part with | .list (.atom "mean" :: .atom name :: .list binders :: _) => some s!"{name} {binders.length}" | _ => none
  if meant.isEmpty then return
  if parts.any fun part => match part with | .list (.atom "know" :: _) => true | _ => false then throwError "{home} defines and proves, and where definitions are plain that takes two packages"
  let some read := read | throwError "nobody read the definitions of {home}"
  let read := read.splitOn "\n" |>.filter (!·.isEmpty)
  unless read == meant do throwError "the text of {home} defines, each with its number of parameters, {", ".intercalate read}, and it declares {", ".intercalate meant}"
  let names := meant.map fun one => (Name.mkSimple home).str (one.splitOn " ").head!
  let (proofs, others) := constants.partition (isProofWithin names)
  for one in proofs do restsOnAllowed one.name
  let held := others.map (·.name)
  unless held.length == names.length && names.all held.contains do throwError "{home} holds {", ".intercalate (held.map toString)}, and it declares {", ".intercalate (names.map toString)}"

def judge (home : String) (form : Form) : MetaM Unit := do
  let .list (.atom "package" :: .atom named :: parts) := form | throwError "not a package"
  unless named == home do throwError "the package says that it is {named}"
  let said := parts.filterMap fun part => match part with | .list (.atom _ :: .atom name :: _ :: _) => some ((Name.mkSimple home).str name) | _ => none
  for part in parts do
    if let .list (_ :: _ :: .list binders :: _) := part then for binder in binders do
      if let .list (.atom name :: _) := binder then if said.contains ((Name.mkSimple home).str name) then throwError "{name} names a value and something that {home} declares"
    if let some (name, type) ← declared home part then
      for one in type.getUsedConstants do
        if one.getRoot == Name.mkSimple home && !said.contains one then throwError "{name} speaks of {one}, which the package does not declare"
      let full := Name.mkSimple home |>.str name
      let some info := (← getEnv).toKernelEnv.find? full | throwError "{full} is declared and not there"
      unless info.levelParams.isEmpty do throwError "{full} speaks of universes"
      let isKnow := match part with | .list (.atom "know" :: _) => true | _ => false
      let check := Declaration.thmDecl { name := full.str "asked", levelParams := [], type, value := mkConst full }
      let ask := Declaration.defnDecl { name := full.str "asked", levelParams := [], type, value := mkConst full, hints := .opaque, safety := .safe }
      match added (← getEnv).toKernelEnv (if isKnow then check else ask) with
      | .ok _ => pure ()
      | .error _ => throwError "{full} is not what the package declares, which is {← try ppExpr type catch _ => pure (format (toString type))}"
      restsOnAllowed full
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
  let given := e.getAppArgs
  let name := e.getAppFn.constName?.getD .anonymous
  let isOfNat := fun (count of : Nat) => given.size == count && (given.extract 0 of).all (·.isConstOf ``Nat)
  if name == ``Nat && given.isEmpty then return "Nat"
  else if name == ``List && isOfNat 1 1 then return "Bytes"
  else if name == ``Eq && given.size == 3 then both "same" given[1]! given[2]!
  else if name == ``Not && given.size == 1 then return s!"(not {← written tongue names given[0]!})"
  else if name == ``LE.le && isOfNat 4 1 then both "le" given[2]! given[3]!
  else if name == ``LT.lt && isOfNat 4 1 then both "lt" given[2]! given[3]!
  else if name == ``GE.ge && isOfNat 4 1 then both "le" given[3]! given[2]!
  else if name == ``GT.gt && isOfNat 4 1 then both "lt" given[3]! given[2]!
  else if name == ``OfNat.ofNat && isOfNat 3 1 && given[1]!.isRawNatLit then written tongue names given[1]!
  else if isOfNat 6 3 then
    match operators.lookup name with
    | some word => both word given[4]! given[5]!
    | none => failure
  else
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

/-- The number that begins at a place, as `digits?` reads one, and the place after it. -/
def numberAt (bytes : ByteArray) (start : Nat) : Option (Nat × Nat) := Id.run do
  let mut at_ := start
  let mut number := 0
  while at_ < bytes.size && 48 ≤ bytes.get! at_ && bytes.get! at_ ≤ 57 do
    number := 10 * number + (bytes.get! at_ - 48).toNat
    at_ := at_ + 1
  if at_ == start || at_ > start + 1 && bytes.get! start == 48 then return none
  return some (number, at_)

/-- Nearly every line of a long proof applies one term to another. Such a line is read here, and any other by `Text.line`. -/
def appliedAt (bytes : ByteArray) (start : Nat) : Option (Nat × Nat × Nat) := do
  guard (start + 4 < bytes.size && bytes.get! start == 101 && bytes.get! (start + 1) == 32 && bytes.get! (start + 2) == 97 && bytes.get! (start + 3) == 32)
  let (f, middle) ← numberAt bytes (start + 4)
  guard (middle < bytes.size && bytes.get! middle == 32)
  let (a, last) ← numberAt bytes (middle + 1)
  guard (last < bytes.size && bytes.get! last == 10)
  return (f, a, last + 1)

def endOfLine (bytes : ByteArray) (start : Nat) : Nat := Id.run do
  let mut at_ := start
  while at_ < bytes.size && bytes.get! at_ != 10 do at_ := at_ + 1
  return at_

def textIn (home written : String) : IO Text := do
  let bytes := written.toUTF8
  let refuse := fun {α : Type} (problem : String) => (throw (IO.userError s!"{home}: {problem}") : IO α)
  let mut text : Text := {}
  let mut at_ := 0
  while at_ < bytes.size do
    if let some (f, a, next) := appliedAt bytes at_ then
      let some one := text.terms[f]? | refuse s!"nothing has the number {f}"
      let some other := text.terms[a]? | refuse s!"nothing has the number {a}"
      text := { text with terms := text.terms.push (.app one other) }
      at_ := next
    else
      let last := endOfLine bytes at_
      if last > at_ then
        match text.line (String.fromUTF8! (bytes.extract at_ last)) with
        | .ok next => text := next
        | .error problem => refuse problem
      at_ := last + 1
  let mut given : NameSet := {}
  for info in text.constants do
    if given.contains info.name then refuse s!"{info.name} is given twice"
    given := given.insert info.name
  return text

def isProvedAlready (env : Kernel.Environment) (info : ConstantInfo) : Bool :=
  match info, env.find? info.name with
  | .thmInfo mine, some (.thmInfo there) => mine.type == there.type && mine.levelParams == there.levelParams
  | _, _ => false

structure Replaying where
  env : Kernel.Environment
  left : NameSet
  made : Array ConstantInfo := #[]
  proofs : Array (Name × Task (Except Kernel.Exception Kernel.Environment)) := #[]

/-- Adds a constant after all that it speaks of, and asks the kernel about it. A theorem is only what it states to all that follows, so its proof is checked beside the rest, in the environment
that was there when it was added. So a proof that rests on itself finds nothing there. No verdict comes before the kernel accepted every proof. -/
partial def replayOne (news : Std.HashMap Name ConstantInfo) (name : Name) (state : Replaying) : IO Replaying := do
  unless state.left.contains name do return state
  let some info := news[name]? | throw (IO.userError s!"{name} is not there")
  let mut state := { state with left := match info with | .inductInfo it => it.all.foldl (·.erase ·) state.left | _ => state.left.erase name }
  for one in info.getUsedConstantsAsSet do state ← replayOne news one state
  let add := fun (state : Replaying) (decl : Declaration) => do
    match added state.env decl with
    | .ok env => return { state with env }
    | .error why => throw (IO.userError (← (why.toMessageData {}).toString))
  match info with
  | .thmInfo it =>
    let (before, decl) := (state.env, Declaration.thmDecl it)
    match before.addDeclWithoutChecking decl with
    | .ok env => return { state with env, proofs := state.proofs.push (name, Task.spawn fun _ => added before decl) }
    | .error why => throw (IO.userError (← (why.toMessageData {}).toString))
  | .defnInfo it => add state (.defnDecl it)
  | .axiomInfo it => add state (.axiomDecl it)
  | .opaqueInfo it => add state (.opaqueDecl it)
  | .quotInfo _ => add state .quotDecl
  | .ctorInfo _ | .recInfo _ => return { state with made := state.made.push info }
  | .inductInfo it =>
    let mut types := []
    for one in it.all do
      let some (.inductInfo each) := news[one]? | throw (IO.userError s!"{one} is no type")
      for used in each.type.getUsedConstantsAsSet do state ← replayOne news used state
      let mut ctors := []
      for ctor in each.ctors do
        let some info := news[ctor]? | throw (IO.userError s!"{ctor} is not there")
        for used in info.getUsedConstantsAsSet do state ← replayOne news used state
        ctors := { name := ctor, type := info.type } :: ctors
      types := { name := one, type := each.type, ctors := ctors.reverse } :: types
    add state (.inductDecl it.levelParams it.numParams types.reverse false)

/-- What the kernel makes itself out of an inductive type has to be what the text says of it. -/
def isMadeSo (env : Kernel.Environment) (info : ConstantInfo) : Bool :=
  match info, env.find? info.name with
  | .ctorInfo said, some (.ctorInfo made) => said == made
  | .recInfo said, some (.recInfo made) => said == made
  | _, _ => false

def replayed (env : Kernel.Environment) (text : Text) : IO Kernel.Environment := do
  let news : Std.HashMap Name ConstantInfo := Std.HashMap.ofList ((text.constants.toList.filter (!isProvedAlready env ·)).map fun info => (info.name, info))
  let mut state : Replaying := { env, left := news.fold (fun all name _ => all.insert name) {} }
  for info in text.constants do state ← replayOne news info.name state
  for info in state.made do unless isMadeSo state.env info do throw (IO.userError s!"{info.name} is not what its type gives")
  for (name, proof) in state.proofs do
    if let .error why := proof.get then throw (IO.userError s!"the proof of {name}: {← (why.toMessageData {}).toString}")
  return state.env

/-- What a line of the package's own text says, as another program read it, is what is judged under its name. -/
def requireValues (home : String) (judged : Text) (said : Option Text) : MetaM Unit := do
  let some said := said | throwError "nobody read what the definitions of {home} say"
  let meant : Std.HashMap Name ConstantInfo := Std.HashMap.ofList (said.constants.toList.map fun info => (info.name, info))
  let definitions := judged.constants.toList.filterMap fun info => if info matches .defnInfo _ then some info.name else none
  let within : Std.HashMap Name Expr := Std.HashMap.ofList (judged.constants.toList.filterMap fun info => if isProofWithin definitions info then info.value? (allowOpaque := true) |>.map (info.name, ·) else none)
  for info in judged.constants do
    match info, meant[info.name]? with
    | .defnInfo here, some (.defnInfo there) =>
      unless here.type == there.type && withProofs within here.value == there.value && here.levelParams == there.levelParams do throwError "{info.name} is not what its line in the text of {home} says"
    | .thmInfo _, none =>
      let needed := judged.constants.toList.any fun one => one.name == info.name.getPrefix && (one.value?.map (·.getUsedConstantsAsSet.contains info.name)).getD false
      unless within.contains info.name && needed do throwError "{info.name} is a theorem that its definition in {home} does not need"
    | _, _ => throwError "{info.name} is not a definition that the text of {home} gives"

structure Bench where
  texts : Std.HashMap String Text := {}
  below : Std.HashMap (List Name × List String) Kernel.Environment := {}

def packageOf : Name → Option String
  | .str `Evolve package => some package
  | _ => none

def rootOf (name : Name) : Name :=
  ((privateToUserName? name).getD name).getRoot

partial def Bench.on (bench : Bench) (modules : List Name) (used : List String) : IO (Kernel.Environment × Bench) := do
  if let some env := bench.below[(modules, used)]? then return (env, bench)
  let (env, bench) ← match used with
    | [] => pure ((← importModules (modules.toArray.map fun module => { module }) {}).toKernelEnv, bench)
    | last :: before =>
      let (env, bench) ← bench.on modules before
      pure (← replayed env ((bench.texts.get? last).getD {}), bench)
  return (env, { bench with below := bench.below.insert (modules, used) env })

def outside (isLake : Bool) (texts : List Text) : List Name :=
  let named := texts.flatMap (·.imports.toList) |>.filter fun module => module != `Init && isLake && (packageOf module).isNone
  `Init :: (named.toArray.qsort Name.lt).toList.eraseReps

def Bench.take (bench : Bench) (isLake isPlain : Bool) (text : Text) (home file : String) (used : List String) : IO Bench := do
  let refuse := fun {α : Type} (why : String) => (throw (IO.userError why) : IO α)
  let next := fun (bench : Bench) => { bench with texts := bench.texts.insert home text }
  if file == "=" then return next bench
  let mine := (`Evolve).str home
  for one in used do unless bench.texts.contains one do refuse s!"{one} is not there for {home}"
  for one in text.imports do
    let isKnown := match packageOf one with | some package => used.contains package | none => one == `Init || isLake && one.getRoot != `Evolve && one.getRoot != `EvolveProver
    unless isKnown do refuse s!"{home} imports {one}, which it does not declare to use"
  let (base, bench) ← bench.on (outside isLake (text :: used.map fun one => (bench.texts.get? one).getD {})) used.reverse
  for info in text.constants do
    let name := info.name
    let shown := (privateToUserName? name).getD name
    let isPrivate := privatePrefix? name == some (.num (`_private ++ mine) 0)
    unless isPrivate || shown.getRoot == Name.mkSimple home || isOnSide base shown info do refuse s!"{name} is declared outside of {home}"
    for one in info.getUsedConstantsAsSet do
      let root := (rootOf one).toString
      if root != home && bench.texts.contains root && !used.contains root then refuse s!"{home} speaks of {one}, which it does not declare to use"
  let env ← try replayed base text catch e => refuse s!"the kernel refuses {home}: {e}"
  for info in text.constants do
    if let .thmInfo proved := info then
      if isProvedAlready base info then
        let _ ← (holdsByItself env proved).toIO { fileName := file, fileMap := default } { env := .ofKernelEnv env }
  let direct := text.imports.toList.filterMap packageOf
  let shared := direct.flatMap fun one => ((bench.texts.get? one).getD {}).constants.toList
  let run ← if file == "-" then
      pure (declare home direct (tongueOf home (home :: direct) (text.constants.toList ++ shared)) (text.constants.filter fun info => !isPrivateName info.name))
    else
      let written ← IO.FS.readFile file
      if let some sign := signOutside written then refuse s!"{home}: a form has no {repr sign} in it"
      match parse (tokens written) with
      | .ok form =>
        let read ← if ← System.FilePath.pathExists s!"{home}.definitions" then some <$> IO.FS.readFile s!"{home}.definitions" else pure none
        let said ← if ← System.FilePath.pathExists s!"{home}.values" then some <$> (IO.FS.readFile s!"{home}.values" >>= textIn home) else pure none
        pure do
          if let .list (_ :: _ :: parts) := form then if isPlain then
            requirePlain home parts text.constants.toList read
            if parts.any fun part => match part with | .list (.atom "mean" :: _) => true | _ => false then requireValues home text said
          judge home form
      | .error problem => refuse s!"{home}: {problem}"
  let _ ← run.toIO { fileName := file, fileMap := default } { env := .ofKernelEnv env }
  return next bench

structure Step where
  home : String
  file : String
  used : List String
  text : Text

def judged (isLake isPlain : Bool) (steps : List Step) : IO UInt32 := do
  let mut bench : Bench := {}
  for step in steps do
    try bench ← bench.take isLake isPlain step.text step.home step.file step.used
    catch e => IO.eprintln s!"{e}"; return 1
  return 0

elab "this_file" : term => return mkStrLit (← getFileName)

/-- What this program says when it judges only the packages of one set of modules. -/
def saidOf (args : List String) (set : Nat) : IO (List String) := do
  let start := if args.contains "--compiled" then #["--"] else #["--run", this_file, "--"]
  let child ← IO.Process.spawn { cmd := (← IO.appPath).toString, args := start ++ args.toArray ++ #["--set", toString set], stdin := .null, stdout := .piped }
  let said ← child.stdout.readToEnd
  let _ ← child.wait
  return said.splitOn "\n"

def planned : IO (List Step) := do
  let mut steps : List Step := []
  for line in (← IO.FS.readFile "plan").splitOn "\n" do
    if let home :: file :: used := line.splitOn " " then
      steps := { home, file, used, text := ← textIn home (← IO.FS.readFile s!"{home}.text") } :: steps
  return steps.reverse

/-- A package is judged with the modules that it and what it uses import, and with no others.
Lean gives an import back only when its process ends, so each set of modules has a process of its own.
This one takes the first set, after the others have ended, so that no two are held at once. -/
def main (args : List String) : IO UInt32 := do
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  let isLake := args.contains "--lake"
  let steps ← planned
  let texts := steps.foldl (fun texts step => texts.insert step.home step.text) ({} : Std.HashMap String Text)
  let modulesOf := fun (step : Step) => outside isLake (step.text :: step.used.map fun one => (texts.get? one).getD {})
  let asked := steps.filter (·.file != "=")
  let sets := (asked.map modulesOf).eraseDups
  let only := fun (set : List Name) => judged isLake (args.contains "--plain") (steps.map fun step => if modulesOf step == set then step else { step with file := "=" })
  if let some set := (args.dropWhile (· != "--set"))[1]? then
    match set.toNat?.bind (sets[·]?) with
    | some set => return ← only set
    | none => IO.eprintln s!"there is no set {set}"; return 1
  let first :: rest := sets | return 0
  if rest.isEmpty then return ← only first
  let others := (← (List.range rest.length).mapM fun one => saidOf args (one + 1)).flatten
  let (mine, _) ← IO.FS.withIsolatedStreams (isolateStderr := false) (only first)
  let said := others ++ mine.splitOn "\n"
  for step in asked do
    let verdict := s!"(verified {step.home})"
    unless said.contains verdict do return 1
    IO.println verdict
  return 0
