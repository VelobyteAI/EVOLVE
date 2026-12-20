import Std

/- Exact matching, the edit window and native scan overlap. A rule stores
   the operation sequence once. An application still checks its real
   requirements and parameters at the current boundary. -/
namespace Lookup

variable {A : Type}

def window (xs : List A) (pos width : Nat) := (xs.drop pos).take width

theorem before (left old new right : List A) (i n : Nat) (h : i + n ≤ left.length) :
    window (left ++ (old ++ right)) i n = window (left ++ (new ++ right)) i n := by
  unfold window
  rw [List.take_drop, List.take_drop, List.take_append_of_le_length h,
      List.take_append_of_le_length h]

theorem after (left old new right : List A) (i n : Nat) :
    window (left ++ (old ++ right)) (left.length + old.length + i) n =
    window (left ++ (new ++ right)) (left.length + new.length + i) n := by
  unfold window
  simp only [← List.drop_drop, List.drop_left]

-- Revision.edit keeps starts before the affected interval, shifts
-- surviving starts past the removed region, and recomputes the middle.
def edited (left old new right : List A) (bound i n : Nat) :=
  if i < left.length + 1 - bound then window (left ++ (old ++ right)) i n
  else if left.length + new.length ≤ i then
    window (left ++ (old ++ right)) (i - new.length + old.length) n
  else window (left ++ (new ++ right)) i n

theorem edit_exact (left old new right : List A) (i n bound : Nat) (h : n ≤ bound) :
    edited left old new right bound i n = window (left ++ (new ++ right)) i n := by
  unfold edited
  split
  · exact before _ _ _ _ _ _ (by omega)
  · split
    · let k := i - (left.length + new.length)
      have p : i - new.length + old.length = left.length + old.length + k := by
        unfold k
        omega
      have q : i = left.length + new.length + k := by
        unfold k
        omega
      rw [p]
      exact (after left old new right k n).trans (congrArg (fun j =>
        window (left ++ (new ++ right)) j n) q.symm)
    · rfl

-- Process a chunk of 'count' possible starts with an overlap of bound-1.
-- The final, short chunk works even when the pattern would exceed the input.
theorem overlap (xs : List A) (base count i n bound : Nat)
    (inside : i < count) (bounded : n ≤ bound) :
    window (window xs base (count + bound - 1)) i n = window xs (base + i) n := by
  unfold window
  rw [List.drop_take, List.drop_drop, List.take_take, Nat.min_eq_left (by omega)]

def eligible (input pattern : List A) (pos : Nat) (accepts : Prop) : Prop :=
  window input pos pattern.length = pattern ∧ accepts

def indexed (input pattern : List A) (pos : Nat) (accepts : Prop) : Prop :=
  input[pos]? = pattern.head? ∧ pos + pattern.length ≤ input.length ∧
  window input pos pattern.length = pattern ∧ accepts

-- A length bucket or head-symbol test cannot drop a valid offer. Facts
-- refer to the current caller and predecessor, even after an edit.
theorem filter_exact (input pattern : List A) (pos : Nat) (accepts : Prop)
    (nonempty : 0 < pattern.length) :
    indexed input pattern pos accepts ↔ eligible input pattern pos accepts := by
  constructor
  · exact fun h => h.2.2
  · rintro ⟨h, permitted⟩
    refine ⟨?_, ?_, h, permitted⟩
    · have e := congrArg List.head? h
      simpa only [window, List.head?_take, if_neg (Nat.ne_of_gt nonempty),
        List.head?_drop] using e
    · have e := congrArg List.length h
      simp only [window, List.length_take, List.length_drop] at e
      omega

end Lookup
