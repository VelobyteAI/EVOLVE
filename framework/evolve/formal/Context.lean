import Std

namespace Context

structure Component (Input Output : Type) where
  accepts : Input → Prop
  returns : Input → Output → Prop
  progress : ∀ i, accepts i → ∃ o, returns i o

variable {A B C D : Type}

def Refines (new old : Component A B) :=
  ∀ x, old.accepts x → new.accepts x ∧ ∀ y, new.returns x y → old.returns x y

def Equal (a b : Component A B) := Refines a b ∧ Refines b a

theorem reflexive (a : Component A B) : Refines a a :=
  fun _ allowed => ⟨allowed, fun _ post => post⟩

theorem transitive {a b c : Component A B} (ab : Refines a b) (bc : Refines b c) :
    Refines a c := by
  intro x ready
  obtain ⟨first, second⟩ := bc x ready
  obtain ⟨pre, post⟩ := ab x first
  exact ⟨pre, fun y h => second y (post y h)⟩

def link (f : Component A B) (g : Component B C) : Component A C where
  accepts x := f.accepts x ∧ ∀ y, f.returns x y → g.accepts y
  returns x z := ∃ y, f.returns x y ∧ g.returns y z
  progress := by
    intro x h
    obtain ⟨y, hy⟩ := f.progress x h.1
    obtain ⟨z, hz⟩ := g.progress y (h.2 y hy)
    exact ⟨z, y, hy, hz⟩

theorem compose {f f' : Component A B} {g g' : Component B C}
    (first : Refines f' f) (second : Refines g' g) :
    Refines (link f' g') (link f g) := by
  intro x h
  obtain ⟨ok, post⟩ := first x h.1
  have ready := fun y r => h.2 y (post y r)
  refine ⟨⟨ok, fun y r => (second y (ready y r)).1⟩, ?_⟩
  rintro z ⟨y, r, s⟩
  exact ⟨y, post y r, (second y (ready y r)).2 z s⟩

theorem congruence {f f' : Component A B} {g g' : Component B C}
    (first : Equal f' f) (second : Equal g' g) :
    Equal (link f' g') (link f g) :=
  ⟨compose first.1 second.1, compose first.2 second.2⟩

theorem associate (f : Component A B) (g : Component B C) (h : Component C D) :
    Equal (link (link f g) h) (link f (link g h)) := by
  constructor
  · rintro x ⟨ready, after⟩
    constructor
    · refine ⟨⟨ready, fun y r => (after y r).1⟩, ?_⟩
      rintro z ⟨y, r, s⟩
      exact (after y r).2 z s
    · rintro w ⟨z, ⟨y, r, s⟩, t⟩
      exact ⟨y, r, z, s, t⟩
  · rintro x ⟨⟨ready, mid⟩, after⟩
    constructor
    · exact ⟨ready, fun y r => ⟨mid y r, fun z s => after z ⟨y, r, s⟩⟩⟩
    · rintro w ⟨y, r, z, s, t⟩
      exact ⟨z, ⟨y, r, s⟩, t⟩

def place (select : A → B) (members : B → Component A C) : Component A C where
  accepts x := (members (select x)).accepts x
  returns x y := (members (select x)).returns x y
  progress x := (members (select x)).progress x

theorem distribute {model : Component A C} (select : A → B) (members : B → Component A C)
    (law : ∀ worker, Refines (members worker) model) :
    Refines (place select members) model :=
  fun x ready => law (select x) x ready

theorem nested {model : Component A D} (outer : A → B)
    (inner : B → A → C) (members : B → C → Component A D)
    (law : ∀ group worker, Refines (members group worker) model) :
    Refines (place outer (fun group => place (inner group) (members group))) model :=
  distribute outer _ (fun group => distribute (inner group) _ (law group))

inductive Realization : {I O : Type} → Component I O → Component I O → Prop where
  | leaf {I O : Type} {actual contract : Component I O} (law : Refines actual contract) :
      Realization actual contract
  | sequence {I M O : Type} {a b : Component I M} {c d : Component M O}
      (first : Realization a b) (second : Realization c d) :
      Realization (link a c) (link b d)
  | replace {I O : Type} {a b c : Component I O}
      (first : Realization a b) (second : Realization b c) : Realization a c
  | choice {I K O : Type} {target : Component I O}
      (select : I → K) (members : K → Component I O)
      (all : ∀ k, Realization (members k) target) :
      Realization (place select members) target

theorem sound {x y : Component A B} (checked : Realization x y) : Refines x y := by
  induction checked with
  | leaf law => exact law
  | sequence _ _ first second => exact compose first second
  | replace _ _ first second => exact transitive first second
  | choice select members _ ih => exact distribute select members ih

structure Commit (S V E : Type) where
  state : S
  visible : V
  effect : E
  left : Nat

abbrev Machine (S V E : Type) := Component (S × Nat) (Commit S V E)

variable {S V E W : Type} {impl model : Machine W V E} {spec : Machine S V E}
variable {view : W → S}

def project (read : W → S) (out : Commit W V E) : Commit S V E :=
  ⟨read out.state, out.visible, out.effect, out.left⟩

def Simulation (read : W → S) (m : Machine W V E) (target : Machine S V E) :=
  ∀ w n, target.accepts (read w,n) → m.accepts (w,n) ∧
    ∀ out, m.returns (w,n) out → target.returns (read w,n) (project read out)

theorem unchanged (m : Machine S V E) : Simulation id m m :=
  fun _ _ ready => ⟨ready, fun _ post => post⟩

theorem substitute (checked : Realization impl model) (base : Simulation view model spec) :
    Simulation view impl spec := by
  intro w n h
  obtain ⟨pre, post⟩ := base w n h
  obtain ⟨start, step⟩ := sound checked _ pre
  exact ⟨start, fun out ok => post out (step out ok)⟩

def Continues (m : Machine S V E) : Prop :=
  ∀ s n out, 0 < n → m.accepts (s, n) → m.returns (s, n) out →
    out.left < n ∧ (0 < out.left → m.accepts (out.state, out.left))

inductive Run (m : Machine S V E) : S → Nat → List (V × E) → S → Prop where
  | done (s) : Run m s 0 [] s
  | issue {s n out rest final}
      (work : 0 < n) (ready : m.accepts (s, n)) (allowed : m.returns (s, n) out)
      (next : Run m out.state out.left rest final) :
      Run m s n ((out.visible, out.effect) :: rest) final

theorem terminate (checked : Simulation view impl spec) (law : Continues spec) (s : W) (n : Nat)
    (ready : 0 < n → spec.accepts (view s,n)) :
    ∃ events final, Run impl s n events final := by
  induction n using Nat.strongRecOn generalizing s with
  | ind n ih =>
    by_cases work : 0 < n
    · have source := ready work
      obtain ⟨pre, post⟩ := checked s n source
      obtain ⟨out, legal⟩ := impl.progress (s,n) pre
      obtain ⟨smaller, again⟩ := law _ _ _ work source (post out legal)
      obtain ⟨tail, final, steps⟩ := ih out.left smaller out.state again
      exact ⟨_, _, .issue work pre legal steps⟩
    · have : n = 0 := Nat.eq_zero_of_not_pos work
      subst n
      exact ⟨[], s, .done s⟩

theorem realize (checked : Simulation view impl spec) (law : Continues spec)
    {s final : W} {n : Nat} {events : List (V × E)}
    (run : Run impl s n events final) (ready : 0 < n → spec.accepts (view s,n)) :
    Run spec (view s) n events (view final) ∧ events.length ≤ n ∧ (0 < n → events ≠ []) := by
  induction run with
  | done => exact ⟨.done _, Nat.le_refl 0, fun h => False.elim (Nat.lt_irrefl 0 h)⟩
  | issue work _ allowed _ ih =>
    have source := ready work
    have old := (checked _ _ source).2 _ allowed
    obtain ⟨smaller, again⟩ := law _ _ _ work source old
    obtain ⟨steps, bound, _⟩ := ih again
    exact ⟨.issue work source old steps, Nat.succ_le_of_lt (Nat.lt_of_le_of_lt bound smaller),
      fun _ => List.cons_ne_nil _ _⟩

theorem unique (spec : Machine S V E)
    (deterministic : ∀ x a b, spec.accepts x → spec.returns x a → spec.returns x b → a = b)
    {s a b : S} {n : Nat} {xs ys : List (V × E)}
    (left : Run spec s n xs a) (right : Run spec s n ys b) :
    (xs, a) = (ys, b) := by
  induction left generalizing ys b with
  | done =>
    cases right with
    | done => rfl
    | issue work => exact False.elim (Nat.lt_irrefl 0 work)
  | issue work ready step _ ih =>
    cases right with
    | done => exact False.elim (Nat.lt_irrefl 0 work)
    | issue _ _ second last =>
      cases deterministic _ _ _ ready step second
      obtain ⟨rfl, rfl⟩ := Prod.mk.inj (ih last)
      rfl

theorem end_to_end (checked : Realization impl model) (base : Simulation view model spec)
    (law : Continues spec)
    (deterministic : ∀ x a b, spec.accepts x → spec.returns x a → spec.returns x b → a = b)
    (start : W) (n : Nat) (work : 0 < n) (ready : spec.accepts (view start,n)) :
    ∃ xs final, Run impl start n xs final ∧ Run spec (view start) n xs (view final) ∧
      xs ≠ [] ∧ xs.length ≤ n ∧
      (∀ ys last, Run impl start n ys last → (ys, view last) = (xs, view final)) ∧
      (∀ ys last, Run spec (view start) n ys last → (ys, last) = (xs, view final)) := by
  have same := substitute checked base
  obtain ⟨xs, final, actual⟩ := terminate same law start n (fun _ => ready)
  obtain ⟨source, bound, live⟩ := realize same law actual (fun _ => ready)
  refine ⟨xs, final, actual, source, live work, bound, ?_, ?_⟩
  · intro ys last other
    exact unique spec deterministic (realize same law other (fun _ => ready)).1 source
  · intro ys last other
    exact unique spec deterministic other source

end Context
