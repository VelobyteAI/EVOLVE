import EvolveProver.Export
open Lean Elab Parser

/-! Compiles one package, and gives out its compiled file, its constants as plain text and what happened to each lemma.
Nothing that this says is believed. The judge asks the kernel about every proof. -/

/-- How much of Lean's own work count goes into a millisecond, as measured on proofs of different kinds. The count is the same on a busy machine. -/
def workInAMillisecond : Nat := 8000

/-- The count misses work that allocates nothing or runs in another thread, so a lemma is also stopped at this many times its limit in processor time.
A slow or crowded machine takes several times as long for the same work, and an honest lemma must not end for that. -/
def grace : Nat := 5

def threadTime : IO Nat := do
  try return ((← IO.FS.readFile "/proc/thread-self/schedstat").splitOn " ").head!.toNat! / 1000000
  catch _ => IO.monoMsNow

/-- The processor time of all threads, and of the programs that this one started and waited for. The system counts it in hundredths of a second. -/
def wholeTime : IO Nat := do
  try
    let said := ((← IO.FS.readFile "/proc/self/stat").splitOn ") ").getLast!.splitOn " "
    return 10 * ((said.drop 11).take 4).foldl (fun all one => all + one.toNat!) 0
  catch _ => IO.monoMsNow

structure Spent where
  work : Nat
  ms : Nat
  whole : Nat

def spending {α : Type} (act : IO α) : IO (α × Spent) := do
  let (ms, whole, work) := (← threadTime, ← wholeTime, ← IO.getNumHeartbeats)
  let done ← act
  return (done, { work := (← IO.getNumHeartbeats) - work, ms := (← threadTime) - ms, whole := (← wholeTime) - whole })

structure Lemma where
  name : String
  line : Nat
  states : String
  deriving Inhabited

def Lemma.fields (one : Lemma) : List (String × Json) := [("lemma", one.name), ("line", one.line), ("states", one.states)]

def wordsOf (text : String) : List String :=
  let (done, last) := text.foldl (init := (([] : List String), "")) fun (done, last) c =>
    if c.isWhitespace then (if last.isEmpty then done else last :: done, "") else (done, last.push c)
  (if last.isEmpty then done else last :: done).reverse

def percent (part whole : Nat) : Nat := (100 * part + whole - 1) / max 1 whole

def tidy (text : String) : String := " ".intercalate (wordsOf text)

def linesOf (text : String) : List String := (text.splitOn "\n").filter fun line => !(wordsOf line).isEmpty

/-- From which byte to which a piece of the text goes. -/
def spanOf (stx : Syntax) : Option (Nat × Nat) :=
  match stx.getPos?, stx.getTailPos? with
  | some first, some last => some (first.byteIdx, last.byteIdx)
  | _, _ => none

def sourceOf (context : InputContext) (stx : Syntax) : String :=
  match spanOf stx with
  | some (first, last) => (String.fromUTF8? (context.fileMap.source.toUTF8.extract first last)).getD ""
  | none => ""

partial def firstName : Syntax → Option String
  | .ident _ _ name _ => some name.toString
  | .node _ _ parts => parts.findSome? firstName
  | _ => none

partial def holds (wanted : Syntax → Bool) (stx : Syntax) : Bool :=
  wanted stx || match stx with | .node _ _ parts => parts.any (holds wanted) | _ => false

def isSpelled (word : String) : Syntax → Bool
  | .atom _ it => it == word
  | _ => false

def isHave (stx : Syntax) : Bool :=
  stx.getNumArgs > 0 && isSpelled "have" stx[0]

/-- The `have`s around a place, the outermost first. -/
partial def havesAt (place : Nat) (stx : Syntax) : List Syntax :=
  match spanOf stx with
  | some (first, last) =>
    if place < first || last < place then [] else
      (if isHave stx then [stx] else []) ++ stx.getArgs.toList.flatMap (havesAt place)
  | none => []

def isDeclaration (stx : Syntax) : Bool := stx.isOfKind ``Command.declaration || stx.isOfKind `lemma

/-- What a command declares, also behind `open … in` and the like. -/
partial def declarationIn (stx : Syntax) : Option Syntax :=
  if isDeclaration stx then some stx else match stx with | .node _ _ parts => parts.findSome? declarationIn | _ => none

def haveName (context : InputContext) (stx : Syntax) : String :=
  let told := ((sourceOf context stx).splitOn ":").headD ""
  (wordsOf told)[1]?.getD "this"

def lemmaOf (context : InputContext) (stx : Syntax) : Lemma :=
  let declared := declarationIn stx
  let stx := declared.getD stx
  let line := (context.fileMap.toPosition (stx.getPos?.getD 0)).line
  let name := (declared.bind fun one => firstName one[1]).getD "a command"
  { name, line, states := tidy (((sourceOf context stx).splitOn ":=").headD "") }

/-- A definition without tactics is mostly only written down. Everything else is limited from the start, also a command that only runs a program. -/
def isLimited (stx : Syntax) : Bool :=
  !((declarationIn stx).any fun one => one[1].isOfKind ``Command.definition) || holds (·.isOfKind ``Term.byTactic) stx

/-- Whether a command proved something, whatever word it used for that. Only what it made can tell. -/
def provesOne (context : InputContext) (env : Environment) (news : Std.HashMap Name ConstantInfo) : IO Bool :=
  news.toList.anyM fun (_, info) => match info with
    | .thmInfo _ => return true
    | .defnInfo _ | .opaqueInfo _ => do
      try return (← (Meta.isProp info.type).run'.toIO { fileName := context.fileName, fileMap := context.fileMap } { env }).1
      catch _ => return true
    | _ => return false

def goalAt (place : Nat) (trees : List InfoTree) : IO (Option String) := do
  let mut best : Option (Nat × ContextInfo × TacticInfo) := none
  for tree in trees do
    best := tree.foldInfo (init := best) fun context info best => match info with
      | .ofTacticInfo tactic => match spanOf tactic.stx with
        | some (first, last) =>
          let size := last - first
          if place < first || last ≤ place || tactic.goalsBefore.isEmpty then best
          else match best with
            | some (least, _, _) => if size ≤ least then some (size, context, tactic) else best
            | none => some (size, context, tactic)
        | none => best
      | _ => best
  let some (_, context, tactic) := best | return none
  return some (← { context with mctx := tactic.mctxBefore }.ppGoals (tactic.goalsBefore.take 1)).pretty

/-- What is known, and what is left to prove. -/
def parted (goal : String) : List (String × Json) :=
  match goal.splitOn "⊢ " with
  | known :: left :: _ =>
    [("known", toJson (linesOf known)), ("left", toJson ("\n".intercalate (linesOf ((left.splitOn "\n\n").headD left))))]
  | _ => []

def contains (text word : String) : Bool := (text.splitOn word).length > 1

def kindOf (said : String) : String :=
  if contains said "maximum number of heartbeats" || contains said "deterministic timeout" then "limit"
  else if contains said "decide" && contains said "is false" then "wrong"
  else if contains said "⊢" then "unfinished"
  else "error"

def stepOf (context : InputContext) (stx : Syntax) (one : Lemma) (trees : List InfoTree) (message : Message) (spent : List (String × Json)) : IO Json := do
  let said ← message.data.toString
  let place := (context.fileMap.ofPosition message.pos).byteIdx
  let around := (havesAt place stx).filterMap fun (part : Syntax) => some (haveName context part, part)
  let inner := around.getLast?.map fun (_, one) => ("have", toJson (tidy (((sourceOf context one).splitOn ":=").headD "")))
  let goal ← if contains said "⊢" then pure (some (((said.splitOn "goals\n").getLast?).getD said)) else goalAt place trees
  let kind := match kindOf said, goal with | "error", some _ => "unfinished" | kind, _ => kind
  let shown := if kind == "limit" then (linesOf said).take 1 else linesOf said
  let step : Lemma := { one with name := ".".intercalate (one.name :: around.map Prod.fst), line := message.pos.line }
  return Json.mkObj (("refused", toJson kind) :: step.fields
    ++ inner.toList ++ (goal.map parted).getD [] ++ spent ++ [("said", toJson ("\n".intercalate (shown.take 80)))])

/-- The kernel's own time for what a command declared, in an order in which each constant follows what it speaks of. -/
partial def askKernel (before : Environment) (news : Std.HashMap Name ConstantInfo) (work : Nat) : IO (Except Kernel.Exception Unit) := do
  let rec visit (name : Name) (state : NameSet × Array ConstantInfo) : NameSet × Array ConstantInfo :=
    match news[name]? with
    | none => state
    | some info =>
      if state.1.contains name then state else
        let state := info.getUsedConstantsAsSet.toList.foldl (fun state one => visit one state) (state.1.insert name, state.2)
        (state.1, state.2.push info)
  let ordered := (news.fold (fun state name _ => visit name state) (({} : NameSet), (#[] : Array ConstantInfo))).2
  let mut env := before.toKernelEnv
  let options := maxRecDepth.set (maxHeartbeats.set {} work) 10000
  for info in ordered do
    let declared := match info with
      | .thmInfo it => some (Declaration.thmDecl it)
      | .defnInfo it => some (Declaration.defnDecl it)
      | .opaqueInfo it => some (Declaration.opaqueDecl it)
      | _ => none
    let some declared := declared | return .ok ()
    match env.addDecl options declared with
    | .ok next => env := next
    | .error why => return .error why
  return .ok ()

/-- The options that would lift the limit, or that leave out errors or work. Any other may be set, since all work counts whatever they say. -/
def isKept (option : String) : Bool :=
  ["maxHeartbeats", "Elab.async"].contains option || ["debug.", "internal."].any (option.startsWith ·)

partial def changesKept : Syntax → Option String
  | .node _ _ parts =>
    let own := match parts[0]?, parts[1]? with
      | some first, some second => if isSpelled "set_option" first then (firstName second).filter isKept else none
      | _, _ => none
    own <|> parts.findSome? changesKept
  | _ => none

partial def tacticLines (context : InputContext) (stx : Syntax) : Nat :=
  if stx.isOfKind ``Term.byTactic then ((sourceOf context stx).splitOn "\n").length
  else stx.getArgs.foldl (fun most part => max most (tacticLines context part)) 0

def remarks (context : InputContext) (stx : Syntax) (one : Lemma) : Array Json :=
  let remark := fun (why : String) => Json.mkObj (("remark", toJson why) :: one.fields)
  let long := if tacticLines context stx > 25 && !holds isHave stx then #[remark "long"] else #[]
  let cases := if holds (fun part => ["interval_cases", "fin_cases"].any (isSpelled · part)) stx then #[remark "cases"] else #[]
  long ++ cases

/-- What came of one command: the state after it, what is said of it, and what it printed. -/
structure Done where
  after : Command.State
  steps : Array Json := #[]
  failed : Bool := false
  heard : String := ""

/-- A lemma that is being worked on, and in which thread. -/
structure Running where
  one : Lemma
  thread : UInt64
  since : Nat
  stopped : IO.CancelToken

/-- What all lemmas share: how long one may take, those that run now, what was said of those that ended, and how many began. -/
structure Course where
  may : Option Nat
  isTogether : Bool := true
  running : IO.Ref (List Running)
  told : IO.Ref (Array (Nat × Array Json))
  begun : IO.Ref Nat

def Course.steps (course : Course) : IO (Array Json) := do
  return ((← course.told.get).qsort fun a b => a.1 < b.1).flatMap (·.2)

def give (out : IO.FS.Stream) (steps : Array Json) (text compiled : ByteArray) : IO Unit :=
  giveParts out [(String.join (steps.toList.map (·.compress ++ "\n"))).toUTF8, text, compiled]

def threadTimeOf (thread : UInt64) : IO Nat := do
  try return ((← IO.FS.readFile s!"/proc/self/task/{thread}/schedstat").splitOn " ").head!.toNat! / 1000000
  catch _ => return 0

/-- How many times its limit a lemma may take in processor time. Alone on a machine a millisecond of that is a millisecond of work.
Where many programs share the processors the same work takes several, and an honest lemma must not end for that. -/
def patience : IO Nat := do
  try
    let load := (((← IO.FS.readFile "/proc/loadavg").splitOn ".").head!).toNat!
    let processors := ((← IO.FS.readFile "/proc/cpuinfo").splitOn "\nprocessor").length
    return if 2 * load < processors then 1 else grace
  catch _ => return grace

/-- While lemmas are worked on, some processor time has to go by in each such stretch. Otherwise they wait for something that will not come. The watch itself takes a little. -/
def stretchMs : Nat := 10000
def leastWorkMs : Nat := 200

/-- How much longer than the most that a lemma may ever take it has to end once it was told to. One that Lean does not count never hears of it.
This ends all lemmas of the package, so it does not hang on `patience`: the kernel's check is in that time too, and is not told to stop. -/
def toEndMs : Nat := 1000

@[extern "evolve_end"] opaque endAtOnce (status : UInt8) : IO Unit

/-- Stops each lemma that takes more processor time than it may, and all of them if one does not even stop then, if other threads and programs do the work, or if nobody works. -/
partial def watch (out : IO.FS.Stream) (course : Course) (ms : Nat) (since : Nat) (worked : Nat × Nat) : IO Unit := do
  IO.sleep 50
  let (now, whole) := (← IO.monoMsNow, ← wholeTime)
  if (← course.running.get).isEmpty then return ← watch out course ms whole (whole, now)
  let worked := if whole ≥ worked.1 + leastWorkMs then (whole, now) else worked
  let most := (← patience) * ms
  for at_ in ← course.running.get do
    let spent := (← threadTimeOf at_.thread) - at_.since
    if spent > most then at_.stopped.set
    let stops := if spent > grace * ms + toEndMs || whole - since > 2 * grace * ms * (← course.begun.get) then some "it was stopped, since it ran on without work that Lean counts"
      else if now - worked.2 > stretchMs then some "it was stopped, since it waits for something and nobody works" else none
    if let some why := stops then
      let step := Json.mkObj (("refused", toJson "limit") :: at_.one.fields ++ [("tactics_ms", toJson spent), ("may_take_ms", toJson ms), ("said", toJson why)])
      give out ((← course.steps).push step) .empty .empty
      IO.eprintln s!"{at_.one.name}: {why}"
      (← IO.getStderr).flush
      endAtOnce 1
  watch out course ms since worked

def ran (context : InputContext) (stx : Syntax) (start : Command.State) (stopped : Option IO.CancelToken := none) : IO (Except Exception Command.State) := do
  let run : EIO Exception (Unit × Command.State) := ((Command.elabCommandTopLevel stx).run { fileName := context.fileName, fileMap := context.fileMap, snap? := none, cancelTk? := stopped }).run start
  return (← run.toBaseIO).map (·.2)

def withOption (state : Command.State) (options : Options) : Command.State :=
  { state with scopes := { state.scopes.head! with opts := options } :: state.scopes.tail!, messages := {}, infoState := { enabled := true } }

/-- What a command made that was not there before it. -/
def newIn (after before : Environment) : Std.HashMap Name ConstantInfo :=
  after.constants.map₂.foldl (init := {}) fun news name info => if info.isUnsafe || info.isPartial || before.constants.map₂.contains name then news else news.insert name info

/-- Has Lean work on one command, and says what came of it. -/
def attempt (context : InputContext) (course : Course) (one : Lemma) (stx : Syntax) (state : Command.State) : IO Done := do
  let some ms := course.may | do
    match ← ran context stx (withOption state state.scopes.head!.opts) with
    | .error why => throw (IO.userError s!"{one.name} could not be read: {← why.toMessageData.toString}")
    | .ok after =>
      let mut heard := ""
      for message in after.messages.toList do if message.severity == .error || !message.isSilent then heard := heard ++ (← message.toString)
      return { after, heard, failed := after.messages.hasErrors }
  let isCapped := isLimited stx
  let most := ms * workInAMillisecond
  let options := debug.skipKernelTC.set (maxHeartbeats.set state.scopes.head!.opts (if isCapped then most / 1000 else maxHeartbeats.defValue)) true
  let stopped ← IO.CancelToken.new
  let mine : Running := { one, thread := ← IO.getTID, since := ← threadTime, stopped }
  if isCapped then course.begun.modify (· + 1); course.running.modify (mine :: ·)
  let (result, tactics) ← spending (ran context stx (withOption state options) stopped)
  let mut heard := ""
  let refusing := fun (kind why : String) (spent : List (String × Json)) => Json.mkObj (("refused", toJson kind) :: one.fields ++ spent ++ [("said", toJson why)])
  let ends := fun (done : Done) => do course.running.modify (·.filter (·.thread != mine.thread)); return done
  let after ← match result with
    | .ok after => pure after
    | .error why =>
      let (kind, why) ← if why.isInterrupt then pure ("limit", s!"it took {tactics.ms} ms of processor time, more than a lemma may") else pure ("error", s!"it could not be read: {← why.toMessageData.toString}")
      return ← ends { after := state, failed := true, heard := s!"{one.name}: {why}\n", steps := #[refusing kind why [("tactics_ms", toJson tactics.ms), ("may_take_ms", toJson ms)]] }
  for message in after.messages.toList do
    if message.severity == .error || !message.isSilent then heard := heard ++ (← message.toString)
  let wrong := after.messages.toList.filter (·.severity == .error)
  let news := newIn after.env state.env
  let isCounted ← if !isCapped && wrong.isEmpty then provesOne context after.env news else pure isCapped
  let mut steps := #[]
  let mut failed := !wrong.isEmpty
  let mut spent := []
  if isCounted then
    let (kernel, checking) ← if wrong.isEmpty && tactics.work < most then spending (askKernel state.env news (max 1 ((most - tactics.work) / 1000))) else pure (.ok (), { work := 0, ms := 0, whole := 0 })
    let work := tactics.work + checking.work
    spent := [("tactics_ms", toJson tactics.ms), ("kernel_ms", toJson checking.ms), ("work", toJson work), ("used_percent", toJson (percent work most)), ("may_take_ms", toJson ms)]
    let refusal ← match kernel with
      | .ok _ => pure (if !wrong.isEmpty then none
          else if work ≥ most then some ("limit", "it took more work than a lemma may")
          else if news.toList.any fun (_, info) => info.getUsedConstantsAsSet.contains ``sorryAx then some ("unfinished", "it rests on sorry") else none)
      | .error .deterministicTimeout => pure (some ("limit", "the kernel took more work than a lemma may"))
      | .error .deepRecursion => pure (some ("limit", "the kernel went deeper than it may"))
      | .error why => pure (some ("error", s!"the kernel does not accept it: {← (why.toMessageData {}).toString}"))
    if let some (kind, why) := refusal then
      heard := heard ++ s!"{one.name}: {why}\n"
      failed := true
      steps := steps.push (refusing kind why spent)
    else if wrong.isEmpty && (declarationIn stx).isSome then
      steps := steps.push (Json.mkObj (("lemma", toJson one.name) :: ("line", toJson one.line) :: spent)) ++ remarks context stx one
  else if wrong.isEmpty then
    if let .error why ← askKernel state.env news 0 then
      let why := s!"the kernel does not accept it: {← (why.toMessageData {}).toString}"
      heard := heard ++ s!"{one.name}: {why}\n"
      failed := true
      steps := steps.push (refusing "error" why [])
  unless wrong.isEmpty do steps := steps ++ (← wrong.mapM fun message => stepOf context stx one after.infoState.trees.toList message spent).toArray
  ends { after, steps, failed, heard }

/-- A plain theorem with its proof left out. What follows it can only use what it states, so all else can go on while its proof is worked on. -/
def withoutProof (stx : Syntax) : Option Syntax :=
  let given := stx[1]
  if !stx.isOfKind ``Command.declaration || !given.isOfKind ``Command.theorem || !given[3].isOfKind ``Command.declValSimple then none
  else if (stx[0].getArgs.toList.drop 1).any (·.getNumArgs > 0) || !holds (·.isOfKind ``Term.byTactic) given[3][1] || given[3][3].getNumArgs > 0 then none
  else
    let left := mkNode ``Command.declValSimple #[given[3][0], mkNode ``Term.sorry #[mkAtom "sorry"], given[3][2], given[3][3]]
    some (stx.setArg 1 (given.setArg 3 left))

/-- A theorem whose proof is worked on beside the rest: what it is called, the environment before it, and the work. -/
structure Beside where
  number : Nat
  states : Std.HashMap Name ConstantInfo
  before : Environment
  work : Task (Except IO.Error Done)

partial def elaborated (context : InputContext) (course : Course) (parser : ModuleParserState) (state : Command.State) (number : Nat := 0) (beside : Array Beside := #[]) :
    IO (Command.State × Array Beside × Bool) := do
  let scope := state.scopes.head!
  let (stx, parser, unread) := parseCommand context { env := state.env, options := scope.opts, currNamespace := scope.currNamespace, openDecls := scope.openDecls } parser {}
  let one := lemmaOf context stx
  let tell := fun (steps : Array Json) => course.told.modify (·.push (number, steps))
  let mut failed := false
  for message in unread.toList do
    IO.eprint (← message.toString)
    failed := true
    tell #[Json.mkObj (("refused", toJson "error") :: { one with line := message.pos.line }.fields ++ [("said", toJson (← message.data.toString))])]
  let further := fun (state : Command.State) (beside : Array Beside) (failed : Bool) => do
    let (state, beside, more) ← elaborated context course parser { state with messages := {}, infoState := { enabled := true } } (number + 1) beside
    return (state, beside, failed || more)
  if isTerminalCommand stx then return (state, beside, failed)
  if course.may.isSome then if let some name := changesKept stx then
    let why := s!"it sets {name}, and no text may change what is counted and reported"
    IO.eprintln s!"{one.name}: {why}"
    tell #[Json.mkObj (("refused", toJson (if name == "maxHeartbeats" then "limit" else "error")) :: one.fields ++ [("said", toJson why)])]
    return ← further state beside true
  if course.may.isSome && course.isTogether then if let some stated := withoutProof stx then
    if let .ok after ← ran context stated (withOption state (Linter.linter.all.set (debug.skipKernelTC.set scope.opts true) false)) then
      unless after.messages.hasErrors do
        let work ← IO.asTask do
          let done ← attempt context course one stx state
          tell done.steps
          return done
        return ← further { after with scopes := state.scopes } (beside.push { number, states := newIn after.env state.env, before := state.env, work }) failed
  let done ← attempt context course one stx state
  tell done.steps
  IO.eprint done.heard
  further done.after beside (failed || done.failed)

/-- Whether the proof left more than the theorem itself, or the theorem holds by definition. -/
def Beside.givesMore (one : Beside) : IO Bool := do
  let .ok done := one.work.get | return false
  if (newIn done.after.env one.before).toList.any fun (name, _) => !(name.isInternalDetail || one.states.contains name) then return true
  let names := one.states.toList.map (·.1)
  names.anyM fun name => return (← (Meta.isRflTheorem name).toIO { fileName := "", fileMap := default } { env := done.after.env }).1

/-- Where a theorem holds by definition, Lean unfolds what it equates, and with its proof left out it can't. What a proof left beside its theorem is not there either. If something after such a theorem fails, all is done once more in order. -/
def failsForLack (course : Course) (beside : Array Beside) : IO Bool := do
  for one in beside do discard <| IO.wait one.work
  let some first ← beside.findM? (·.givesMore) | return false
  return (← course.told.get).any fun (number, steps) => number > first.number && steps.any fun step => (step.getObjValAs? String "refused").toOption.any (· != "limit")

/-- Lean numbers the helper theorems of a proof, as `_proof_1`, from what was there before it. Two proofs that are worked on side by side both begin at the same number,
and only one theorem of a name can go into the module. If such two differ, all is done once more in order. Where a proof failed, the package is refused anyway. -/
def sharesHelper (env : Environment) (beside : Array Beside) : IO Bool := do
  let worked ← beside.mapM fun one => return (one, ← IO.ofExcept one.work.get)
  if worked.any (·.2.failed) then return false
  let mut made := env.constants.map₂.foldl (·.insert) ({} : Std.HashMap Name ConstantInfo)
  for (one, done) in worked do
    for (name, info) in (newIn done.after.env one.before).toList do
      if one.states.contains name then continue
      if let some other := made[name]? then
        unless info.type == other.type && info.levelParams == other.levelParams && info.value? (allowOpaque := true) == other.value? (allowOpaque := true) do return true
      made := made.insert name info
  return false

/-- Writes a module as this version of Lean imports it: a newer one wants a tree of all names beside it, which only its own call for parts makes. -/
def saved : System.FilePath → Name → ModuleData → IO Unit := by
  first
  | exact fun place name data => saveModuleDataParts name #[(place, data)]
  | exact saveModuleData

/-- The module with each theorem as its proof was worked out beside the rest. -/
def joined (env : Environment) (beside : Array Beside) : IO (ModuleData × Bool) := do
  let mut found : Std.HashMap Name ConstantInfo := {}
  let mut failed := false
  for one in beside do
    let done ← IO.ofExcept one.work.get
    IO.eprint done.heard
    if done.failed then failed := true else
      let news := newIn done.after.env one.before
      for (name, stated) in one.states.toList do
        unless (news[name]?.map fun info => info.type == stated.type && info.levelParams == stated.levelParams) == some true do
          throw (IO.userError s!"{name} states something else once its proof is left out")
      found := news.fold (·.insert) found
  let data ← mkModuleData env
  let own := data.constNames.foldl (·.insert) ({} : NameSet)
  let more := (found.toArray.filter fun (name, _) => !own.contains name)
  return ({ data with
    constNames := data.constNames ++ more.map (·.1)
    constants := (data.constants.map fun info => (found[info.name]?).getD info) ++ more.map (·.2) }, failed)

unsafe def main (args : List String) : IO UInt32 := do
  let home :: file :: words := args.filter (· != "--") | return 2
  let lends := numbersAfter "--lend" words
  let may := (words.dropWhile (· != "--lemma"))[1]?.bind (·.toNat?)
  initSearchPath (← IO.appDir).parent.get! (((← IO.getEnv "LEAN_PATH").map System.SearchPath.parse).getD [])
  enableInitializersExecution
  let options := Elab.async.set (if words.contains "--strict" then autoImplicit.set {} false else {}) false
  let read := fun (file : String) => do
    let text ← IO.FS.readFile file
    let context := mkInputContext text file
    let (header, parser, unread) ← parseHeader context
    let ends := ((header : Syntax).getTailPos?.map (·.byteIdx)).getD 0
    return (context, header, parser, unread, (text.toUTF8.extract 0 ends).data)
  let (home, file, loaded) ← match lends with
    | none => pure (home, file, none)
    | some (at_, idle) => do
      let (context, header, _, unread, headed) ← read file
      if unread.hasErrors then IO.Process.exit isNotMine
      let (env, unread) ← processHeader header options unread context (leakEnv := true)
      if unread.hasErrors then IO.Process.exit isNotMine
      lend at_ idle (← filesOf env.header.moduleNames)
      let #[asked] ← System.FilePath.readDir "source/Evolve" | IO.Process.exit isNotMine
      pure ((asked.path.fileStem.getD home), asked.path.toString, some (headed, env))
  let out ← answerChannel
  let course : Course := { may, running := ← IO.mkRef [], told := ← IO.mkRef #[], begun := ← IO.mkRef 1 }
  let ended : IO UInt32 := do
    give out (← course.steps) .empty .empty
    IO.Process.exit 1
  let (context, header, parser, unread, headed) ← read file
  let (env, unread) ← if unread.hasErrors then pure (← mkEmptyEnvironment, unread) else match loaded with
    | none => processHeader header options unread context (leakEnv := true)
    | some (same, env) => if headed == same then pure (env, unread) else IO.Process.exit isNotMine
  if unread.hasErrors then
    for message in unread.toList do IO.eprint (← message.toString)
    return ← ended
  let env := env.setMainModule (`Evolve |>.str home)
  if let some ms := may then discard <| IO.asTask (watch out course ms (← wholeTime) (← wholeTime, ← IO.monoMsNow)) .dedicated
  try
    let begun := Command.mkState env {} options
    let mut (state, beside, failed) ← elaborated context course parser begun
    if (← failsForLack course beside) || (!failed && (← sharesHelper state.env beside)) then
      course.told.set #[]
      (state, beside, failed) ← elaborated context { course with isTogether := false } parser begun
    let (data, more) ← joined state.env beside
    if failed || more then return ← ended
    let text ← IO.asTask (textOf data)
    let (_, place) ← IO.FS.createTempFile
    saved place env.mainModule data
    let compiled ← IO.FS.readBinFile place
    give out (← course.steps) (← IO.ofExcept text.get) compiled
    IO.Process.exit 0
  catch why => IO.eprintln s!"{why}"; ended
