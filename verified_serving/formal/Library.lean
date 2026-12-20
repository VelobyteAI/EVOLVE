import Std

/- Semantic kernel for permanent presets. A realization contains all observations owed
   to its caller. The abstract observation type can include a trace and state effects. -/
namespace Verified

theorem consEq {a b : Int} {xs ys : List Int} (head : a = b) (tail : xs = ys) :
    a :: xs = b :: ys := by rw [head, tail]

structure Family (Context Point Obs : Type) where
  legal : Context → Point → Prop
  run : Context → Point → Obs

variable {C P O : Type}

structure Preset (a b : Family C P O) where
  bind : P → P
  total : ∀ ctx p, a.legal ctx p → b.legal ctx (bind p)
  exactAt : ∀ ctx p, a.legal ctx p → a.run ctx p = b.run ctx (bind p)

namespace Preset
variable {a b c : Family C P O}

def same (a : Family C P O) : Preset a a where
  bind := id
  total := fun _ _ h => h
  exactAt := fun _ _ _ => rfl

def chain (x : Preset a b) (y : Preset b c) : Preset a c where
  bind := y.bind ∘ x.bind
  total := fun ctx p h => y.total ctx (x.bind p) (x.total ctx p h)
  exactAt := fun ctx p h =>
    (x.exactAt ctx p h).trans (y.exactAt ctx (x.bind p) (x.total ctx p h))

end Preset

-- Preserve both the historical source identity and a route to a current family.
structure Registry (Key Context Point Obs : Type) where
  source : Key → Option (Family Context Point Obs)
  active : Key → Option (Family Context Point Obs)

variable {K : Type}

def Reachable (s : Registry K C P O) (a : Family C P O) : Prop :=
  ∃ k b, s.active k = some b ∧ Nonempty (Preset a b)

def Valid (s : Registry K C P O) : Prop :=
  ∀ k a, s.source k = some a → Reachable s a

structure Admission (s t : Registry K C P O) : Prop where
  immutable : ∀ k a, s.source k = some a → t.source k = some a
  old : ∀ k a, s.active k = some a → Reachable t a
  fresh : ∀ k a, t.source k = some a → s.source k ≠ some a → Reachable t a

-- Concrete constructors of the admission judgement. Fresh definitions add
-- a durable source and an active identity at the same key. A specialization
-- retires only discovery of the source, never the source itself.
section
variable [DecidableEq K]

def insert (s : Registry K C P O) (key : K) (entry : Family C P O) : Registry K C P O where
  source := fun k => if k = key then some entry else s.source k
  active := fun k => if k = key then some entry else s.active k

theorem insert_admissible (s : Registry K C P O) (key : K) (entry : Family C P O)
    (unused : s.source key = none) (vacant : s.active key = none) :
    Admission s (insert s key entry) where
  immutable := by
    intro k a ha
    by_cases h : k = key
    · simp [h, unused] at ha
    · simpa [insert, h] using ha
  old := by
    intro k a ha
    by_cases h : k = key
    · simp [h, vacant] at ha
    · exact ⟨k, a, by simpa [insert, h] using ha, ⟨Preset.same a⟩⟩
  fresh := by
    intro k a ha previous
    by_cases h : k = key
    · exact ⟨k, a, by simpa [insert, h] using ha, ⟨Preset.same a⟩⟩
    · exact False.elim (previous (by simpa [insert, h] using ha))

def retire (s : Registry K C P O) (key : K) : Registry K C P O where
  source := s.source
  active := fun k => if k = key then none else s.active k

theorem retire_admissible (s : Registry K C P O) (key destination : K)
    {a b : Family C P O} (different : destination ≠ key)
    (original : s.active key = some a) (target : s.active destination = some b)
    (relationship : Preset a b) : Admission s (retire s key) where
  immutable := fun _ _ h => h
  old := by
    intro k f found
    by_cases h : k = key
    · rw [h, original] at found
      have eqn := Option.some.inj found
      subst f
      exact ⟨destination, b, by simpa [retire, different] using target, ⟨relationship⟩⟩
    · exact ⟨k, f, by simpa [retire, h] using found, ⟨Preset.same f⟩⟩
  fresh := fun _ _ h previous => False.elim (previous h)

end

-- Registering a proven equality changes only the equivalence index.
theorem retain_admissible (s : Registry K C P O) : Admission s s where
  immutable := fun _ _ h => h
  old := fun k a h => ⟨k, a, h, ⟨Preset.same a⟩⟩
  fresh := fun _ _ h previous => False.elim (previous h)

theorem preserveReachable {s t : Registry K C P O} (step : Admission s t)
    {a : Family C P O} (h : Reachable s a) : Reachable t a := by
  obtain ⟨k, b, found, ⟨x⟩⟩ := h
  obtain ⟨l, c, target, ⟨y⟩⟩ := step.old k b found
  exact ⟨l, c, target, ⟨x.chain y⟩⟩

theorem preserve {s t : Registry K C P O} (step : Admission s t) (before : Valid s) :
    Valid t := by
  intro k a admitted
  by_cases h : s.source k = some a
  · exact preserveReachable step (before k a h)
  · exact step.fresh k a admitted h

inductive History : Registry K C P O → Registry K C P O → Prop
  | start (s) : History s s
  | next {s t u} : History s t → Admission t u → History s u

theorem permanent {s t : Registry K C P O} (steps : History s t) (before : Valid s) :
    Valid t ∧ ∀ k a, s.source k = some a → t.source k = some a := by
  induction steps with
  | start => exact ⟨before, fun _ _ h => h⟩
  | next _ step ih =>
    exact ⟨preserve step ih.1, fun k a h => step.immutable k a (ih.2 k a h)⟩

theorem replay {s t : Registry K C P O} (steps : History s t) (before : Valid s)
    {k : K} {a : Family C P O} (pinned : s.source k = some a)
    (ctx : C) (p : P) (h : a.legal ctx p) :
    ∃ l b q, t.active l = some b ∧ b.legal ctx q ∧ b.run ctx q = a.run ctx p := by
  obtain ⟨valid, kept⟩ := permanent steps before
  obtain ⟨l, b, found, ⟨x⟩⟩ := valid k a (kept k a pinned)
  exact ⟨l, b, x.bind p, found, x.total ctx p h, (x.exactAt ctx p h).symm⟩

-- A producer can change representation if the new consumer discharges its own
-- requirements on exactly that producer's outputs.
theorem compose {X A B Y : Type} (f : X → A) (g : A → Y)
    (producer : X → B) (consumer : B → Y) (decode : B → A)
    (pre : X → Prop) (good : B → Prop)
    (emits : ∀ x, pre x → good (producer x))
    (faithful : ∀ x, pre x → decode (producer x) = f x)
    (accepts : ∀ b, good b → consumer b = g (decode b)) :
    ∀ x, pre x → consumer (producer x) = g (f x) := by
  intro x hx
  rw [accepts _ (emits x hx), faithful x hx]

-- Exact indexed lookup on a bounded, contiguous operation pattern. The index
-- merely narrows candidates. It cannot remove an exact matching occurrence.
theorem postings {A : Type} [DecidableEq A] (entries : List A)
    (key : A → List Nat) (accepts : A → Bool) (pat : List Nat) :
    (entries.filter (fun e => decide (key e = pat))).filter accepts =
    entries.filter (fun e => decide (key e = pat) && accepts e) := by
  simp only [List.filter_filter, Bool.and_comm]

-- Model the separate publisher. An authenticated proof binds an exact pair of
-- trees and a verification attempt. External code must establish that binding
-- and the atomicity of the protected update.
namespace Publication

structure Ticket where
  repo : Nat
  request : Nat
  base : Nat
  head : Nat
  tree : Nat
  checker : Nat
  run : Nat
  attempt : Nat
deriving DecidableEq

variable (read : Nat → Registry K C P O)

structure Receipt where
  ticket : Ticket
  checked : Admission (read ticket.base) (read ticket.tree)

def commit (live : Ticket) (r : Receipt read) : Nat :=
  if live = r.ticket then live.tree else live.base

theorem stale (live : Ticket) (r : Receipt read) (changed : live ≠ r.ticket) :
    commit read live r = live.base := if_neg changed

-- A stale or competing decision can be discarded at any point in a
-- chain. Every earlier pin still replays on the resulting catalogue.
theorem keep_pin {s : Registry K C P O} (live : Ticket) (r : Receipt read)
    (past : History s (read live.base)) (initial : Valid s)
    {key : K} {a : Family C P O} (pinned : s.source key = some a)
    (ctx : C) (p : P) (legal : a.legal ctx p) :
    ∃ l b q, (read (commit read live r)).active l = some b ∧
      b.legal ctx q ∧ b.run ctx q = a.run ctx p := by
  apply replay _ initial pinned ctx p legal
  unfold commit
  split
  · next same =>
      subst live
      exact History.next past r.checked
  · exact past

end Publication

end Verified
