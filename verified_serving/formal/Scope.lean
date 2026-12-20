import Std

namespace Scope

-- Logical transition and immediately adjacent guarantees of a protected call.
structure Op where
  effect : Nat
  requires : List Nat
  emits : List Nat

def covers (available needed : List Nat) : Bool :=
  needed.all fun fact => available.contains fact

def valid (ambient facts : List Nat) : List Nat → List Op → List Nat → Bool
  | [], [], last => facts == last
  | effect :: rest, op :: tail, last =>
    op.effect == effect && covers (facts ++ ambient) op.requires &&
    valid ambient op.emits rest tail last
  | _, _, _ => false

-- The effect sequence is preserved. No call may depend on an internal fact
-- established by a non-adjacent producer.
theorem effects (ambient facts pattern : List Nat) (calls : List Op) (last : List Nat)
    (h : valid ambient facts pattern calls last = true) :
    calls.map Op.effect = pattern := by
  induction pattern generalizing calls facts with
  | nil =>
    cases calls with
    | nil => rfl
    | cons _ _ => simp [valid] at h
  | cons e rest ih =>
    cases calls with
    | nil => simp [valid] at h
    | cons op tail =>
      simp only [valid, Bool.and_eq_true, beq_iff_eq] at h
      simp only [List.map_cons, h.1.1, ih _ _ h.2]

theorem requirements (ambient facts pattern : List Nat) (op : Op) (calls : List Op)
    (last : List Nat) (h : valid ambient facts pattern (op :: calls) last = true) :
    ∀ fact ∈ op.requires, fact ∈ facts ++ ambient := by
  cases pattern with
  | nil => simp [valid] at h
  | cons e rest =>
    simp only [valid, Bool.and_eq_true] at h
    simpa [covers] using h.1.2

end Scope

namespace Calls

-- Count prefill rows, independent of how concurrent rows are batched.
def steps (requests prompt chunk : Nat) : Nat :=
  requests * ((prompt + chunk - 1) / chunk)

theorem exact_chunks (requests prompt chunk : Nat) (p : 0 < prompt) (c : 0 < chunk) :
    steps requests prompt chunk = requests * ((prompt - 1) / chunk + 1) := by
  unfold steps
  rw [show prompt + chunk - 1 = prompt - 1 + chunk by omega, Nat.add_div_right _ c]

-- A nonempty request consumes the maximum permitted row. A proof of
-- fewer rows refers to this recurrence, irrespective of batch packing.
theorem next_row (prompt chunk : Nat) (p : 0 < prompt) (c : 0 < chunk) :
    steps 1 prompt chunk = steps 1 (prompt - min prompt chunk) chunk + 1 := by
  rw [exact_chunks _ _ _ p c]
  by_cases small : prompt ≤ chunk
  · have short : prompt - 1 < chunk := by omega
    rw [Nat.div_eq_of_lt short, show min prompt chunk = prompt by omega, Nat.sub_self]
    have hc : chunk - 1 < chunk := by omega
    simp [steps, Nat.div_eq_of_lt hc]
  · have large : 0 < prompt - min prompt chunk := by omega
    rw [exact_chunks _ _ _ large c]
    have split : prompt - 1 = (prompt - min prompt chunk - 1) + chunk := by omega
    rw [split, Nat.add_div_right _ c]
    simp

inductive Schedule (chunk : Nat) : Nat → Nat → Prop
  | empty : Schedule chunk 0 0
  | take {prompt rows} (p : 0 < prompt)
      (rest : Schedule chunk (prompt - min prompt chunk) rows) :
      Schedule chunk prompt (rows + 1)

theorem measured_rows {prompt chunk rows : Nat} (c : 0 < chunk)
    (history : Schedule chunk prompt rows) : steps 1 prompt chunk = rows := by
  induction history with
  | empty =>
    have h : chunk - 1 < chunk := by omega
    simp [steps, Nat.div_eq_of_lt h]
  | take p _ ih => rw [next_row _ _ p c, ih]

theorem batch_rows {prompt chunk rows : Nat} (batch : Nat) (c : 0 < chunk)
    (history : Schedule chunk prompt rows) : steps batch prompt chunk = batch * rows := by
  rw [← measured_rows c history]
  simp [steps]

end Calls
