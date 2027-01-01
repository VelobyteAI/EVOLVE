import EvolveProver.Export
import EvolveProver.Plain
open Lean Elab Parser Meta

/-! Says what the definitions of a package mean, from nothing but their text. It compiles nothing and sees no compiled file of the package.
The text is read first, and only what `kinds` lists is elaborated, so no code of the package runs here. The judge compares these terms with what it judges. -/

/-- The type and the value that one line gives to its name. -/
def valueOf (stx : Syntax) : TermElabM (Expr × Expr) := do
  let signature := stx[1][2]
  Term.withoutErrToSorry <| Term.elabBinders signature[0].getArgs fun parameters => do
    let type ← Term.elabType signature[1][0][1]
    Term.synthesizeSyntheticMVarsNoPostponing
    let value ← Term.elabTermEnsuringType stx[1][3][1] type
    Term.synthesizeSyntheticMVarsNoPostponing
    return (← instantiateMVars (← mkForallFVars parameters type), ← instantiateMVars (← mkLambdaFVars parameters value))

def valued (place : Name) (definitions : List Syntax) : CoreM Unit := do
  for stx in definitions do
    let name := place ++ stx[1][1][0].getId
    let (type, value) ← (valueOf stx).run'.run'
    if type.hasMVar || value.hasMVar || type.hasFVar || value.hasFVar then throwError "{name} leaves something open, so its line does not say what it is"
    if type.hasSorry || value.hasSorry then throwError "{name} cannot be read"
    if type.hasLevelParam || value.hasLevelParam then throwError "{name} speaks of universes"
    addDecl (.defnDecl { name, levelParams := [], type, value, hints := .regular (getMaxHeight (← getEnv) value + 1), safety := .safe })

structure Read where
  context : InputContext
  state : ModuleParserState
  imports : List Name
  headed : ByteArray

def readHead (file : String) : IO Read := do
  let text ← IO.FS.readFile file
  let context := mkInputContext text file
  let (header, state, unread) ← parseHeader context
  for one in unread.toList do refuse (← one.toString)
  let ends := ((header : Syntax).getTailPos?.map (·.byteIdx)).getD 0
  return { context, state, imports := (headerToImports header).toList.map (·.module), headed := text.toUTF8.extract 0 ends }

unsafe def aroundIn (read : Read) (base : List Name) : IO Around := do
  requireBase read.imports base
  aroundOf (← importModules (read.imports.toArray.map fun module => { module }) {} (leakEnv := true) (loadExts := true)) base

def told (home file : String) (read : Read) (around : Around) : IO UInt32 := do
  let (told, definitions) ← try definitionsOf home read.context read.state around read.imports
    catch problem => IO.eprintln s!"{home} may hold plain definitions only: {problem}"; return (2 : UInt32)
  let place := Name.mkSimple home
  let options := autoImplicit.set {} false
  try
    let (_, state) ← (valued place definitions).toIO { fileName := file, fileMap := read.context.fileMap, options, currNamespace := place } { env := around.env.setMainModule (`Evolve |>.str home) }
    giveParts (← answerChannel) [told.toUTF8, ← textOf (← mkModuleData state.env)]
    return (0 : UInt32)
  catch problem => IO.eprintln s!"what {home} defines cannot be read: {problem}"; return (1 : UInt32)

/-- With `--lend` it reads what stands in that place of each package that brings the same imports. -/
unsafe def main (args : List String) : IO UInt32 := do
  let home :: file :: words := args.filter (· != "--") | return 2
  let base := (words.takeWhile (· != "--lend")).map String.toName
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  enableInitializersExecution
  let some (at_, idle) := numbersAfter "--lend" words | do
    try
      let read ← readHead file
      told home file read (← aroundIn read base)
    catch problem => IO.eprintln s!"{home} may hold plain definitions only: {problem}"; return (2 : UInt32)
  let loaded ← readHead file
  let around ← Runtime.markPersistent (← aroundIn loaded base)
  lend at_ idle (← filesOf around.env.header.moduleNames)
  let #[asked] ← System.FilePath.readDir "source/Evolve" | IO.Process.exit isNotMine
  let read ← try readHead asked.path.toString catch _ => IO.Process.exit isNotMine
  unless read.headed.data == loaded.headed.data do IO.Process.exit isNotMine
  IO.Process.exit (← told (asked.path.fileStem.getD home) asked.path.toString read around).toUInt8
