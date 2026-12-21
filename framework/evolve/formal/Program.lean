import Std

namespace Program

def Authorized (allowed used : List Nat) : Prop :=
  ∀ c ∈ used, c ∈ allowed

def authorizedBool (allowed used : List Nat) : Bool :=
  used.all fun c => decide (c ∈ allowed)

theorem authorized_of_bool {allowed used : List Nat}
    (h : authorizedBool allowed used = true) : Authorized allowed used := by
  intro c hc
  simp only [authorizedBool, List.all_eq_true, decide_eq_true_eq] at h
  exact h c hc

structure CapSpec where
  capId : Nat
  transition : Nat
  needs : List Nat
  effect : Nat

def capsValid (allowedTrans allowedNeeds : List Nat) (caps : List CapSpec) : Bool :=
  caps.all fun c =>
    decide (c.transition ∈ allowedTrans) &&
    c.needs.all fun n => decide (n ∈ allowedNeeds)

theorem capsValid_sound {allowedTrans allowedNeeds : List Nat} {caps : List CapSpec}
    (h : capsValid allowedTrans allowedNeeds caps = true) :
    ∀ c ∈ caps, c.transition ∈ allowedTrans ∧ ∀ n ∈ c.needs, n ∈ allowedNeeds := by
  intro c hc
  simp only [capsValid, List.all_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h
  exact h c hc

structure HandleState where
  live : Nat
  released : Nat

def acquire (s : HandleState) (n : Nat) : HandleState :=
  ⟨s.live + n, s.released⟩

def consume (s : HandleState) (n : Nat) : HandleState :=
  ⟨s.live - n, s.released + n⟩

theorem consume_le_conserves {s : HandleState} {n : Nat} (h : n ≤ s.live) :
    (consume s n).live + (consume s n).released = s.live + s.released := by
  simp only [consume]
  omega

structure HandleLedger where
  localLive : Nat
  stateLive : Nat
  acquired : Nat
  consumed : Nat

def balanced (h : HandleLedger) : Prop :=
  h.localLive + h.stateLive + h.consumed = h.acquired

def stepLedger (h : HandleLedger) (acq cons nextLocal nextState : Nat) : HandleLedger :=
  ⟨nextLocal, nextState, h.acquired + acq, h.consumed + cons⟩

theorem stepLedger_balanced {h : HandleLedger} {acq cons nextLocal nextState : Nat}
    (inv : balanced h)
    (delta : nextLocal + nextState + cons = h.localLive + h.stateLive + acq) :
    balanced (stepLedger h acq cons nextLocal nextState) := by
  unfold balanced stepLedger at *
  omega

theorem init_balanced (inHandles : Nat) :
    balanced ⟨inHandles, 0, inHandles, 0⟩ := by
  unfold balanced
  omega

theorem return_clean {h : HandleLedger} (inv : balanced h)
    (noLocal : h.localLive = 0) (noState : h.stateLive = 0) :
    h.consumed = h.acquired := by
  unfold balanced at inv
  omega

def execLoop {S : Type} (step : S → Bool × S) : Nat → S → Nat × S × Bool
  | 0, s => (0, s, false)
  | fuel + 1, s =>
    match (step s).1 with
    | true => (1, (step s).2, true)
    | false =>
      ((execLoop step fuel (step s).2).1 + 1,
       (execLoop step fuel (step s).2).2.1,
       (execLoop step fuel (step s).2).2.2)

theorem execLoop_bound {S : Type} (step : S → Bool × S) (fuel : Nat) (s : S) :
    (execLoop step fuel s).1 ≤ fuel := by
  induction fuel generalizing s with
  | zero => exact Nat.le_refl 0
  | succ n ih =>
    unfold execLoop
    cases (step s).1 with
    | true => exact Nat.succ_le_succ (Nat.zero_le n)
    | false => exact Nat.succ_le_succ (ih (step s).2)

theorem execLoop_preserves {S : Type} (inv : S → Prop) (step : S → Bool × S)
    (preserve : ∀ s, inv s → inv (step s).2)
    (fuel : Nat) (s : S) (hs : inv s) :
    inv (execLoop step fuel s).2.1 := by
  induction fuel generalizing s with
  | zero => exact hs
  | succ n ih =>
    unfold execLoop
    cases (step s).1 with
    | true => exact preserve s hs
    | false => exact ih (step s).2 (preserve s hs)

theorem execLoop_breaks {S : Type} (inv : S → Prop) (measure : S → Nat)
    (step : S → Bool × S)
    (dec : ∀ s, inv s → (step s).1 = false → inv (step s).2 ∧ measure (step s).2 < measure s)
    (fuel : Nat) (s : S) (hs : inv s) (bounded : measure s < fuel) :
    (execLoop step fuel s).2.2 = true := by
  induction fuel generalizing s with
  | zero => exact False.elim (Nat.not_lt_zero _ bounded)
  | succ n ih =>
    unfold execLoop
    cases hbr : (step s).1 with
    | true => rfl
    | false =>
      have h := dec s hs hbr
      exact ih (step s).2 h.1 (Nat.lt_of_lt_of_le h.2 (Nat.le_of_lt_succ bounded))

inductive ServiceOutcome where
  | stop
  | progress
  | waitReady
  | internal
  deriving DecidableEq

def execService {S : Type} (step : S → ServiceOutcome × S) : Nat → S → Nat × S × Bool
  | 0, s => (0, s, false)
  | fuel + 1, s =>
    match (step s).1 with
    | .stop => (1, (step s).2, true)
    | .progress =>
      ((execService step fuel (step s).2).1 + 1,
       (execService step fuel (step s).2).2.1,
       (execService step fuel (step s).2).2.2)
    | .waitReady =>
      ((execService step fuel (step s).2).1 + 1,
       (execService step fuel (step s).2).2.1,
       (execService step fuel (step s).2).2.2)
    | .internal =>
      ((execService step fuel (step s).2).1 + 1,
       (execService step fuel (step s).2).2.1,
       (execService step fuel (step s).2).2.2)

theorem execService_bound {S : Type} (step : S → ServiceOutcome × S) (fuel : Nat) (s : S) :
    (execService step fuel s).1 ≤ fuel := by
  induction fuel generalizing s with
  | zero => exact Nat.le_refl 0
  | succ n ih =>
    unfold execService
    cases (step s).1 with
    | stop => exact Nat.succ_le_succ (Nat.zero_le n)
    | progress => exact Nat.succ_le_succ (ih (step s).2)
    | waitReady => exact Nat.succ_le_succ (ih (step s).2)
    | internal => exact Nat.succ_le_succ (ih (step s).2)

theorem execService_preserves {S : Type} (inv : S → Prop) (step : S → ServiceOutcome × S)
    (preserve : ∀ s, inv s → inv (step s).2)
    (fuel : Nat) (s : S) (hs : inv s) :
    inv (execService step fuel s).2.1 := by
  induction fuel generalizing s with
  | zero => exact hs
  | succ n ih =>
    unfold execService
    cases (step s).1 with
    | stop => exact preserve s hs
    | progress => exact ih (step s).2 (preserve s hs)
    | waitReady => exact ih (step s).2 (preserve s hs)
    | internal => exact ih (step s).2 (preserve s hs)

theorem execService_terminates {S : Type} (inv : S → Prop) (work idle : S → Nat)
    (maxIdle : Nat) (step : S → ServiceOutcome × S)
    (hProgress : ∀ s, inv s → (step s).1 = .progress →
      inv (step s).2 ∧ work (step s).2 < work s ∧ idle (step s).2 ≤ maxIdle)
    (hWait : ∀ s, inv s → (step s).1 = .waitReady →
      inv (step s).2 ∧ work (step s).2 < work s ∧ idle (step s).2 ≤ maxIdle)
    (hInternal : ∀ s, inv s → (step s).1 = .internal →
      inv (step s).2 ∧ work (step s).2 ≤ work s ∧ idle (step s).2 < idle s)
    (fuel : Nat) (s : S) (hs : inv s)
    (bounded : work s * (maxIdle + 1) + idle s < fuel) :
    (execService step fuel s).2.2 = true := by
  induction fuel generalizing s with
  | zero => exact False.elim (Nat.not_lt_zero _ bounded)
  | succ n ih =>
    unfold execService
    cases h : (step s).1 with
    | stop => rfl
    | progress =>
      obtain ⟨inv', wlt, ile⟩ := hProgress s hs h
      have hmul : (work (step s).2 + 1) * (maxIdle + 1) ≤ work s * (maxIdle + 1) :=
        Nat.mul_le_mul_right (maxIdle + 1) wlt
      rw [Nat.succ_mul] at hmul
      exact ih (step s).2 inv' (by omega)
    | waitReady =>
      obtain ⟨inv', wlt, ile⟩ := hWait s hs h
      have hmul : (work (step s).2 + 1) * (maxIdle + 1) ≤ work s * (maxIdle + 1) :=
        Nat.mul_le_mul_right (maxIdle + 1) wlt
      rw [Nat.succ_mul] at hmul
      exact ih (step s).2 inv' (by omega)
    | internal =>
      obtain ⟨inv', wle, ilt⟩ := hInternal s hs h
      have hmul : work (step s).2 * (maxIdle + 1) ≤ work s * (maxIdle + 1) :=
        Nat.mul_le_mul_right (maxIdle + 1) wle
      exact ih (step s).2 inv' (by omega)

theorem idle_bounded (maxIdle : Nat) (hIdle : 1 ≤ maxIdle ∧ maxIdle ≤ 64)
    (outcomes : List ServiceOutcome) (noStutter : ∀ o ∈ outcomes, o ≠ .internal)
    (hasProgress : .progress ∈ outcomes) (hasStop : .stop ∈ outcomes) :
    1 ≤ maxIdle ∧ maxIdle ≤ 64 ∧
    (∀ o ∈ outcomes, o = .stop ∨ o = .progress ∨ o = .waitReady) ∧
    .progress ∈ outcomes ∧ .stop ∈ outcomes := by
  refine ⟨hIdle.1, hIdle.2, ?_, hasProgress, hasStop⟩
  intro o ho
  have hne := noStutter o ho
  cases o with
  | stop => exact Or.inl rfl
  | progress => exact Or.inr (Or.inl rfl)
  | waitReady => exact Or.inr (Or.inr rfl)
  | internal => exact False.elim (hne rfl)

end Program
