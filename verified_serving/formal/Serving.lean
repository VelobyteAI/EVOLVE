import Std

namespace Verified

-- A predictor can be inaccurate. Its effect on the result is constrained by
-- the proof of the combined step under every permitted prediction.
theorem predictor {X P Y : Type} (target : X → Y) (combined : X → P → Y)
    (allowed : X → P → Prop) (predict : X → P)
    (ok : ∀ x, allowed x (predict x))
    (sound : ∀ x p, allowed x p → combined x p = target x) :
    ∀ x, combined x (predict x) = target x :=
  fun x => sound x _ (ok x)

-- The callable owns auxiliary state. Only committed target steps survive.
variable {S Token : Type}

def verifyBlock [DecidableEq Token] (target : S → Token × S) (state : S) :
    List Token → List Token × S
  | [] => ([ (target state).1 ], (target state).2)
  | guess :: rest =>
    let (token, next) := target state
    if guess = token then
      let (tail, finalState) := verifyBlock target next rest
      (token :: tail, finalState)
    else ([token], next)

def advance (target : S → Token × S) (state : S) : Nat → List Token × S
  | 0 => ([], state)
  | n + 1 =>
    let (token, next) := target state
    let (tail, last) := advance target next n
    (token :: tail, last)

theorem verify_correct [DecidableEq Token] (target : S → Token × S) (s : S)
    (guesses : List Token) :
    let out := verifyBlock target s guesses
    0 < out.1.length ∧ out.1.length ≤ guesses.length + 1 ∧
      out = advance target s out.1.length := by
  induction guesses generalizing s with
  | nil => simp [verifyBlock, advance]
  | cons g rest ih =>
    by_cases h : g = (target s).1
    · specialize ih (target s).2
      simp only [verifyBlock, h, ↓reduceIte, List.length_cons, advance]
      exact ⟨by omega, Nat.succ_le_succ ih.2.1,
        congrArg (fun pair => ((target s).1 :: pair.1, pair.2)) ih.2.2⟩
    · simp [verifyBlock, h, advance]

theorem chunking {A : Type} (step : S → A → S) (start : S) (chunks : List (List A)) :
    chunks.foldl (fun s xs => xs.foldl step s) start = chunks.flatten.foldl step start := by
  induction chunks generalizing start with
  | nil => rfl
  | cons head tail ih => simp [ih, List.foldl_append]

-- A transition receipt is acceptable only at the current owner, generation
-- and committed offset. This allows optimistic parallel work but fences late writes.
structure Ticket where
  request : Nat
  owner : Nat
  epoch : Nat
  offset : Nat
  deriving DecidableEq

def commit (current proposed : Ticket) (count : Nat) : Option Ticket :=
  if current = proposed ∧ count > 0 then
    some { current with offset := current.offset + count }
  else none

theorem stale (current proposed : Ticket) (count : Nat) (late : current ≠ proposed) :
    commit current proposed count = none := by simp [commit, late]

theorem once (current proposed next : Ticket) (count : Nat)
    (h : commit current proposed count = some next) :
    next.offset > current.offset ∧ ∀ n, commit next proposed n = none := by
  unfold commit at h
  split at h
  · rename_i ok
    obtain ⟨rfl, pos⟩ := ok
    have hx := Option.some.inj h
    subst next
    constructor
    · exact Nat.lt_add_of_pos_right pos
    · intro n
      apply stale
      intro eqn
      have eq' := congrArg Ticket.offset eqn
      simp at eq'
      omega
  · contradiction

-- A lease can make progress or change worker. Even a round trip to the
-- original owner advances the generation. Neither operation changes request.
inductive Change where
  | progressed (additional : Nat) -- actual advance is one plus additional
  | moved (destination : Nat)

def successor (t : Ticket) : Change → Ticket
  | .progressed n => {t with offset := t.offset + n + 1}
  | .moved d => {t with owner := d, epoch := t.epoch + 1}

def rank (t : Ticket) := t.epoch + t.offset

theorem rank_grows (t : Ticket) (action : Change) :
    rank t < rank (successor t action) := by
  cases action <;> simp only [rank, successor] <;> omega

theorem history_bound (t : Ticket) (actions : List Change) :
    rank t + actions.length ≤ rank (actions.foldl successor t) ∧
    (actions.foldl successor t).request = t.request := by
  induction actions generalizing t with
  | nil => simp
  | cons action rest ih =>
    obtain ⟨bound, same⟩ := ih (successor t action)
    refine ⟨?_, ?_⟩
    · have := rank_grows t action
      simp only [List.length_cons, List.foldl_cons]
      omega
    · rw [List.foldl_cons, same]
      cases action <;> rfl

theorem never_reused (t : Ticket) (action : Change) (rest : List Change) (n : Nat) :
    commit ((action :: rest).foldl successor t) t n = none := by
  apply stale
  intro same
  have bound := (history_bound t (action :: rest)).1
  rw [same, List.length_cons] at bound
  omega

-- The state machine models a single request. A cancellation revokes
-- commit authority immediately while an outstanding call keeps its borrow.
inductive Slot (H : Type) where
  | ready (ticket : Ticket) (state : H)
  | borrowed (ticket : Ticket) (state : H)
  | cancelling (ticket : Ticket) (state : H)
  | closed

namespace Slot
variable {H : Type}

def owned : Slot H → List H
  | .closed => []
  | .ready _ s | .borrowed _ s | .cancelling _ s => [s]

def cancel : Slot H → Slot H × List H
  | .ready _ old => (.closed, [old])
  | .borrowed t old => (.cancelling t old, [])
  | s => (s, [])

-- Settle only after a completion fence. The provider submitted either a
-- fresh handle with a ticket, or a failure with no surviving allocation.
def settle (action : Change) (receipt : Ticket) (candidate : Option H) :
    Slot H → Slot H × List H
  | .borrowed t old =>
    match candidate with
    | none => (.closed, [old])
    | some fresh =>
      if t = receipt then (.ready (successor t action) fresh, [old])
      else (.closed, [old, fresh])
  | .cancelling _ old => (.closed, old :: candidate.toList)
  | s => (s, candidate.toList)

theorem cancel_preserves (s : Slot H) :
    (cancel s).2 ++ owned (cancel s).1 = owned s := by
  cases s <;> rfl

theorem never_free_borrow (t : Ticket) (old : H) :
    (cancel (.borrowed t old)).2 = [] ∧ (cancel (.borrowed t old)).1 = .cancelling t old :=
  ⟨rfl, rfl⟩

theorem cancelled_result (t receipt : Ticket) (old : H) (new : Option H) (a : Change) :
    settle a receipt new (cancel (.borrowed t old)).1 = (.closed, old :: new.toList) := rfl

theorem reject_late (t receipt : Ticket) (h : t ≠ receipt) (old fresh : H) (a : Change) :
    settle a receipt (some fresh) (.borrowed t old) = (.closed, [old, fresh]) := by
  simp [settle, h]

-- Count handles with multiplicity. Every old or returned handle remains
-- owned or released exactly once. Fresh physical identities are required
-- separately by the callable boundary.
theorem balance (s : Slot H) (a : Change) (receipt : Ticket) (new : Option H) :
    let result := settle a receipt new s
    (result.2 ++ owned result.1).Perm (owned s ++ new.toList) := by
  cases s with
  | ready t old =>
    cases new with
    | none => simp [settle,owned]
    | some fresh => exact List.Perm.swap old fresh []
  | borrowed t old =>
    by_cases h : t = receipt <;> cases new <;> simp [settle,h,owned]
  | cancelling _ _ => simp [settle, owned]
  | closed => simp [settle,owned]

end Slot

end Verified
