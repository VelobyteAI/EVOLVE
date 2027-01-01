import Lean
open Lean Parser

/-- The kinds of term that a plain definition is made of. What is not here is refused, such as `by` and `by_elab`:
a term that runs code could change how the definitions after it are read. -/
def kinds : List Name :=
  [nullKind, numLitKind, scientificLitKind, fieldIdxKind, ``Command.optDeclSig, ``Term.typeSpec, ``Term.explicitBinder, ``Term.app, ``Term.paren, ``Term.typeAscription,
   ``Term.proj, ``Term.type, ``Term.prop, ``Term.arrow, ``Term.depArrow, ``Term.forall, ``Term.fun, ``Term.basicFun, ``Term.hole, ``Term.cdot, ``explicitBinders, `Lean.Parser.Term.hygienicLParen, `hygieneInfo,
   ``unbracketedExplicitBinders, ``binderIdent, ``coeNotation, ``termIfThenElse]
  ++ ["term[_]", "term∃_,_", "term¬_", "term-_", "term⊤", "term⊥", "termℕ", "termℤ", "termℝ", "term_∧_", "term_∨_", "term_↔_", "term_=_", "term_≠_", "term_<_", "term_>_", "term_≤_", "term_≥_", "term_∣_", "term_+_", "term_-_", "term_*_", "term_/_", "term_%_", "term_^_", "term_×_", "term_∘_"].map Name.mkSimple

def isPlain (word : String) : Bool :=
  !word.isEmpty && !word.front.isDigit && word.all fun c => c.isAlphanum && c.toNat < 128 || c == '_'

def refuse {α : Type} (why : String) : IO α := throw (IO.userError why)

def wordOf (stx : Syntax) : IO String :=
  match stx with
  | .ident _ raw (.str .anonymous word) _ => if raw.toString == word && isPlain word then return word else refuse s!"{raw} is not a plain word"
  | _ => refuse s!"{stx} is not a plain word"

partial def requirePlain (stx : Syntax) : IO Unit := do
  if let .node _ kind parts := stx then
    unless kinds.contains kind do refuse s!"a plain definition is not made of {kind}"
    parts.forM requirePlain
  if let .ident _ raw .. := stx then
    unless raw.all fun c => c.isAlphanum && c.toNat < 128 || c == '_' || c == '.' || c == '\'' || '₀' ≤ c && c ≤ '₉' do refuse s!"a name is letters, digits and _ . ' ₀ to ₉, and this is not: {repr raw.toString}"
  if let .missing := stx then refuse "something is missing"

partial def tokensOf : Syntax → List String
  | .node _ _ parts => parts.toList.flatMap tokensOf
  | .atom _ word => [word]
  | .ident _ raw _ _ => [raw.toString]
  | .missing => ["?"]

def isNothing (stx : Syntax) : Bool := stx.getPos?.isNone

def parameters (binder : Syntax) : IO Nat := do
  unless binder.isOfKind ``Term.explicitBinder && isNothing binder[3] do refuse s!"a parameter is written (name : type), not {" ".intercalate (tokensOf binder)}"
  let _ ← binder[1].getArgs.mapM wordOf
  return binder[1].getNumArgs

def definition (stx : Syntax) : IO (String × Nat) := do
  unless stx.isOfKind ``Command.declaration && stx[1].isOfKind ``Command.definition do refuse s!"{stx.getKind} is not a plain definition"
  unless isNothing stx[0] do refuse s!"a plain definition has nothing before `def`, and here is {" ".intercalate (tokensOf stx[0])}"
  let #[_, name, signature, value, deriving_] := stx[1].getArgs | refuse "this Lean writes a definition in another way"
  let word ← wordOf name[0]
  unless isNothing name[1] && isNothing deriving_ do refuse s!"{word} has more to it than a name, parameters, a type and a value"
  let #[_, body, ending, where_] := value.getArgs | refuse s!"{word} is not given by one term"
  unless value.isOfKind ``Command.declValSimple && isNothing ending && isNothing where_ do refuse s!"{word} is not given by one term"
  if isNothing signature[1] then refuse s!"{word} does not say its type"
  let many ← signature[0].getArgs.mapM parameters
  requirePlain signature
  requirePlain body
  return (word, many.foldl (· + ·) 0)

partial def commands (context : InputContext) (scope : ParserModuleContext) (state : ModuleParserState) (found : Array Syntax) : IO (Array Syntax) := do
  let (stx, state, said) := parseCommand context scope state {}
  for one in said.toList do refuse (← one.toString)
  if stx.isOfKind ``Command.eoi then return found
  commands context scope state (found.push stx)

partial def leavesOf : Syntax → List Syntax
  | .node _ _ parts => parts.toList.flatMap leavesOf
  | leaf => [leaf]

/-- What the parser found, written out again: its tokens, and a space for each sign between them. -/
def lineOf (stx : Syntax) : String :=
  let spelled := (leavesOf stx).filterMap fun leaf => match leaf with
    | .atom (.original _ _ after _) word => some (word, after.toString.length)
    | .ident (.original _ _ after _) raw .. => some (raw.toString, after.toString.length)
    | _ => none
  match spelled.reverse with
  | [] => ""
  | (last, _) :: before => String.join (before.reverse.map fun (word, gap) => word.pushn ' ' gap) ++ last

def layout (home : String) (imports : List Name) (definitions : List Syntax) : String :=
  String.join (imports.map fun one => s!"import {one}\n") ++ s!"\nnoncomputable section\n\nnamespace {home}\n\n" ++ "\n".intercalate (definitions.map lineOf) ++ s!"\n\nend {home}\n"

/-- The imported modules, found to bring nothing that changes what a text means, and the first parts of all names that they have. -/
structure Around where
  env : Environment
  roots : NameSet

def requireNew (around : Around) (roots : List Name) : IO Unit := do
  let env := around.env
  if let some name := roots.find? around.roots.contains then refuse s!"it would hide {name}, which the imported modules have"
  if let some name := roots.find? env.isNamespace then refuse s!"it would open {name}, which the imported modules have"

/-- Which modules of the base a file imports may not change what its text means, so none of them brings an instance, another name for something or a syntax. -/
def requireSilent (env : Environment) (base : List Name) : IO Unit := do
  let ours := base.filterMap env.getModuleIdx?
  let isOurs := fun (name : Name) => (env.getModuleIdxFor? name).any ours.contains
  let isSpoken := fun (kind : Name) => (parserExtension.getState env).kinds.contains kind && !kind.hasMacroScopes && !isPrivateName kind
  let macros := (Elab.macroAttribute.ext.getState env).table.fold (init := []) fun found kind entries =>
    if isSpoken kind then entries.map (·.declName) ++ found else found
  let readers := (Elab.Term.termElabAttribute.ext.getState env).table.fold (init := []) fun found kind entries =>
    if isSpoken kind then entries.map (·.declName) ++ found else found
  let words := env.constants.fold (init := []) fun found name _ => if isSpoken name then name :: found else found
  let isOfStructure := fun (name : Name) => match name with | .str _ "_sizeOf_inst" => true | _ => false
  let brought := ours.flatMap fun module =>
    ((Meta.instanceExtension.ext.getModuleEntries env module).toList.filterMap fun entry => match entry with | .global one | .scoped _ one => one.globalName?.filter (!isOfStructure ·))
    ++ (PersistentEnvExtension.getModuleEntries Meta.defaultInstanceExtension env module).toList.map (·.instanceName)
    ++ (PersistentEnvExtension.getModuleEntries aliasExtension env module).toList.map (·.1)
    ++ (Meta.unificationHintExtension.ext.getModuleEntries env module).toList.map fun entry => match entry with | .global one | .scoped _ one => one.val
  if let some name := brought.head? <|> (words ++ macros ++ readers).find? isOurs then
    refuse s!"it rests on a base that brings {name}, an instance, another name or a syntax, which can change what a text means"

def aroundOf (env : Environment) (base : List Name) : IO Around := do
  requireSilent env base
  return { env, roots := env.constants.fold (init := {}) fun roots name _ => roots.insert ((privateToUserName? name).getD name).getRoot }

def requireBase (imports : List Name) (base : List Name) : IO Unit := do
  unless imports.contains `Init do refuse "it does without Lean's own beginning"
  for one in imports do unless one == `Init || base.contains one do refuse s!"it imports {one}, which is no module of the base"

/-- Says each definition of a file with its number of parameters, if the file holds plain definitions and nothing else. -/
def definitionsOf (home : String) (context : InputContext) (state : ModuleParserState) (around : Around) (imports : List Name) : IO (String × List Syntax) := do
  let place := Name.mkSimple home
  let frame := [["noncomputable", "section"], ["namespace", home], ["end", home]]
  let definitions := (← commands context { env := around.env, options := {}, currNamespace := place } state #[]).toList.filter fun one => !frame.contains (tokensOf one)
  let made ← definitions.mapM definition
  for one in definitions do if (lineOf one).any (fun (c : Char) => c.toNat < 32) then refuse s!"a definition is one line, and this is not: {repr (lineOf one)}"
  let text := context.fileMap.source
  let written := layout home (imports.filter (· != `Init)) definitions
  unless text == written do
    let (found, wanted) := ((text.splitOn "\n").zip (written.splitOn "\n")).find? (fun (a, b) => a != b) |>.getD ("", "")
    refuse s!"the file is not its imports and definitions in the one layout that they have; a line is {repr found} and not {repr wanted}"
  requireNew around (place :: made.map fun one => Name.mkSimple one.1)
  return (String.join (made.map fun (word, many) => s!"{word} {many}\n"), definitions)
