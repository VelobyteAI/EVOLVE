import Std

/- A step may use a private predictor and migrate its request state. These
   details are absent from the observable stream. State includes whatever
   the target must remember for all subsequent calls. -/
namespace Trace

variable {S Token W : Type} (next : S → Token × S) (stop : Token → Bool)

def oracle (s : S) : Nat → List Token × S
  | 0 => ([], s)
  | n + 1 =>
    let p := next s
    if stop p.1 then ([p.1], p.2)
    else (p.1 :: (oracle p.2 n).1, (oracle p.2 n).2)

structure Block (S Token : Type) where
  tokens : List Token
  state : S
  halted : Bool

def push (t : Token) (b : Block S Token) : Block S Token :=
  ⟨t :: b.tokens, b.state, b.halted⟩

def finish (b : Block S Token) (tail : List Token × S) : List Token × S :=
  if b.halted then (b.tokens, b.state)
  else (b.tokens ++ tail.1, tail.2)

-- The step law talks about any legal continuation, including one that
-- crosses a worker boundary. An accelerator is free to realize it differently.
def Law (s : S) (b : Block S Token) (grant : Nat) : Prop :=
  0 < b.tokens.length ∧ b.tokens.length ≤ grant ∧
  ∀ fuel, finish b (oracle next stop b.state fuel) =
    oracle next stop s (b.tokens.length + fuel)

def verify [DecidableEq Token] (s : S) : List Token → Block S Token
  | [] => ⟨[(next s).1], (next s).2, stop (next s).1⟩
  | guess :: guesses =>
    let p := next s
    if stop p.1 then ⟨[p.1], p.2, true⟩
    else if guess = p.1 then push p.1 (verify p.2 guesses)
    else ⟨[p.1], p.2, false⟩

private theorem finish_push (x : Token) (b : Block S Token) (tail : List Token × S) :
    finish (push x b) tail = (x :: (finish b tail).1, (finish b tail).2) := by
  cases h : b.halted <;> simp [finish, push, h]

-- Arbitrary wrong guesses, a stop inside a block, and the last granted
-- token are all covered. No assumption is made about predictor accuracy.
theorem verify_law [DecidableEq Token] (s : S) (guesses : List Token) :
    Law next stop s (verify next stop s guesses) (guesses.length + 1) := by
  induction guesses generalizing s with
  | nil =>
    cases h : stop (next s).1 <;>
      simp [Law, verify, finish, Nat.add_comm 1, oracle, h]
  | cons g gs ih =>
    cases h : stop (next s).1 with
    | true => simp [Law, verify, finish, Nat.add_comm 1, oracle, h]
    | false =>
      by_cases hit : g = (next s).1
      · obtain ⟨_, within, faithful⟩ := ih (next s).2
        simp only [Law, verify, h, Bool.false_eq_true, ↓reduceIte, hit, List.length_cons]
        refine ⟨Nat.succ_pos _, Nat.succ_le_succ within, ?_⟩
        intro fuel
        rw [finish_push]
        simp only [push, List.length_cons, Nat.succ_add, faithful fuel, oracle, h,
          Bool.false_eq_true, ↓reduceIte]
      · simp [Law, verify, finish, Nat.add_comm 1, oracle, h, hit]

-- A physical handle may include a worker ID, cached proposals, random
-- seeds and an encoding. Only its interpretation crosses a handoff.
variable (viewState : W → S)

inductive Run : W → Nat → List Token → W → Prop
  | done (w) : Run w 0 [] w
  | move {w dest k xs last} (faithful : viewState dest = viewState w)
      (later : Run dest k xs last) : Run w k xs last
  | more {w dest xs ys last grant fuel}
      (valid : Law next stop (viewState w) ⟨xs, viewState dest, false⟩ grant)
      (granted : grant ≤ xs.length + fuel)
      (later : Run dest fuel ys last) :
      Run w (xs.length + fuel) (xs ++ ys) last
  | stopped {w dest xs grant fuel}
      (valid : Law next stop (viewState w) ⟨xs, viewState dest, true⟩ grant)
      (granted : grant ≤ xs.length + fuel) :
      Run w (xs.length + fuel) xs dest

theorem exact_trace {w k xs last} (exec : Run next stop viewState w k xs last) :
    (xs, viewState last) = oracle next stop (viewState w) k := by
  induction exec with
  | done => rfl
  | move faithful _ ih => rwa [← faithful]
  | @more w dest xs ys last grant fuel valid _ _ ih =>
    have h := valid.2.2 fuel
    simp only [finish, Bool.false_eq_true, ↓reduceIte, ← ih] at h
    exact h
  | @stopped w dest xs grant fuel valid _ => exact valid.2.2 fuel

theorem schedule_independent {w v k xs ys a b}
    (same : viewState w = viewState v)
    (left : Run next stop viewState w k xs a)
    (right : Run next stop viewState v k ys b) :
    xs = ys ∧ viewState a = viewState b := by
  have h := exact_trace next stop viewState left
  rw [same, ← exact_trace next stop viewState right] at h
  exact Prod.mk.inj h


-- One contract from a supplied prompt to the committed reply. The starting
-- prefix may be empty, restored or already local. The remaining prompt may
-- be cut at any boundaries. The generation handle can belong to any worker
-- whose logical state is the result of ingesting the prompt.
theorem request_correct {Input : Type} (consume : S → Input → S) (initial : S)
    (cached : List Input) (chunks : List (List Input)) (warm w last : W)
    (restore : viewState warm = cached.foldl consume initial)
    (ingest : viewState w = chunks.foldl (fun s xs => xs.foldl consume s) (viewState warm))
    {limit output} (generation : Run next stop viewState w limit output last) :
    (output, viewState last) =
      oracle next stop ((cached ++ chunks.flatten).foldl consume initial) limit := by
  rw [exact_trace next stop viewState generation, ingest, restore, List.foldl_append]
  have law : ∀ s, chunks.foldl (fun state xs => xs.foldl consume state) s =
      chunks.flatten.foldl consume s := by
    clear ingest
    induction chunks with
    | nil => intro s; rfl
    | cons _ _ ih => intro s; simp [ih, List.foldl_append]
  rw [law]

-- Every request can have a different stopping rule. The observer sees
-- only committed tokens. Keep the view of a cancelled request as proof
-- data, even when the runtime has already released its physical handle.
structure Cursor (W Token : Type) where
  handle : W
  emitted : List Token
  remaining : Nat
  cancelled : Bool

def completion (c : Cursor W Token) : List Token × S :=
  let suffix := oracle next stop (viewState c.handle) c.remaining
  (c.emitted ++ suffix.1, suffix.2)

inductive Event : Cursor W Token → Cursor W Token → Prop
  | move {w v out fuel} (faithful : viewState v = viewState w) :
      Event ⟨w, out, fuel, false⟩ ⟨v, out, fuel, false⟩
  | cancel {w out fuel} :
      Event ⟨w, out, fuel, false⟩ ⟨w, out, fuel, true⟩
  | step {w v out fuel grant xs halted}
      (valid : Law next stop (viewState w) ⟨xs, viewState v, halted⟩ grant)
      (bounded : grant ≤ xs.length + fuel) :
      Event ⟨w, out, xs.length + fuel, false⟩
        ⟨v, out ++ xs, if halted then 0 else fuel, false⟩

theorem event_preserves {a b : Cursor W Token}
    (h : Event next stop viewState a b) :
    completion next stop viewState a = completion next stop viewState b ∧
    b.remaining ≤ a.remaining ∧
    (a.emitted ≠ b.emitted → b.remaining < a.remaining) := by
  cases h with
  | move same => simp [completion, same]
  | cancel => simp [completion]
  | @step w v out fuel grant xs halted valid bounded =>
    have progress : 0 < xs.length := valid.1
    have law := valid.2.2 fuel
    refine ⟨?_, ?_, ?_⟩
    · cases halted <;> simp [completion, ← law, finish, oracle, List.append_assoc]
    · cases halted <;> simp only [Bool.false_eq_true, ↓reduceIte] <;> omega
    · intro
      cases halted <;> simp only [Bool.false_eq_true, ↓reduceIte] <;> omega

theorem live {a b : Cursor W Token} (e : Event next stop viewState a b) :
    a.cancelled = false := by cases e <;> rfl

variable {Id : Type} (stops : Id → Token → Bool)

-- An accepted completion is committed to one specific request. Interleave
-- arbitrary such events, including transfers and cancellation. The proof
-- does not assume synchronized scheduling, a batch size or a cache layout.
inductive History : (Id → Cursor W Token) → (Id → Cursor W Token) → Prop
  | start (f) : History f f
  | extend {f g h} (past : History f g) (r : Id)
      (event : Event next (stops r) viewState (g r) (h r))
      (other : ∀ j, j ≠ r → g j = h j) : History f h

theorem independent {f g : Id → Cursor W Token}
    (run : History next viewState stops f g) (j : Id) :
    completion next (stops j) viewState (f j) = completion next (stops j) viewState (g j) ∧
    (g j).remaining ≤ (f j).remaining ∧
    ((f j).cancelled = true → f j = g j) := by
  induction run with
  | start => simp
  | @extend g h past r event other ih =>
    by_cases hj : j = r
    · subst j
      have step := event_preserves next (stops r) viewState event
      refine ⟨ih.1.trans step.1, Nat.le_trans step.2.1 ih.2.1, ?_⟩
      intro cancelled
      have ready := live next (stops r) viewState event
      rw [← ih.2.2 cancelled, cancelled] at ready
      contradiction
    · rw [← other j hj]
      exact ih

-- The full reply is fixed in advance. Every observed prefix, including
-- one ending at cancellation, is a prefix of that reply. Finished streams
-- have exactly the oracle's output and logical final state.
theorem visible {f g : Id → Cursor W Token} (run : History next viewState stops f g)
    (j : Id) (empty : (f j).emitted = []) :
    let expected := oracle next (stops j) (viewState (f j).handle) (f j).remaining
    (∃ rest, (g j).emitted ++ rest = expected.1) ∧
    ((g j).remaining = 0 → ((g j).emitted, viewState (g j).handle) = expected) := by
  have same := (independent next viewState stops run j).1
  unfold completion at same
  simp only [empty, List.nil_append] at same
  constructor
  · exact ⟨_, congrArg Prod.fst same.symm⟩
  · intro exhausted
    simpa only [exhausted, oracle, List.append_nil] using same.symm

-- With floating point, consuming the whole prompt once need not agree
-- with appending the same IDs one at a time. The saved split distinguishes
-- the original prefill from committed autoregressive updates.
section Replay
variable (prefill : List Token → S) (choose : S → Token) (consume : S → Token → S)

def target (s : S) : Token × S := (choose s, consume s (choose s))

def rebuild (history : List Token) (split : Nat) : S :=
  (history.drop split).foldl consume (prefill (history.take split))

theorem replay_split (prompt committed : List Token) :
    rebuild prefill consume (prompt ++ committed) prompt.length =
      committed.foldl consume (prefill prompt) := by
  simp [rebuild]

theorem oracle_fold (s : S) (k : Nat) :
    (oracle (target choose consume) stop s k).2 =
      (oracle (target choose consume) stop s k).1.foldl consume s := by
  induction k generalizing s with
  | zero => rfl
  | succ k ih =>
    cases h : stop (choose s)
    · simpa [oracle, target, h] using ih (consume s (choose s))
    · simp [oracle, target, h]

theorem replay_after_generation (prompt : List Token) {start last : W} {k xs}
    (initial : viewState start = prefill prompt)
    (exec : Run (target choose consume) stop viewState start k xs last) :
    rebuild prefill consume (prompt ++ xs) prompt.length = viewState last := by
  have h := exact_trace (target choose consume) stop viewState exec
  rw [initial] at h
  have fold := oracle_fold stop choose consume (prefill prompt) k
  rw [← h] at fold
  rw [replay_split]
  exact fold.symm

end Replay

end Trace
