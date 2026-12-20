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

def place (select : A → B) (fleet : B → Component A C) : Component A C where
  accepts x := (fleet (select x)).accepts x
  returns x y := (fleet (select x)).returns x y
  progress x := (fleet (select x)).progress x

theorem distribute {model : Component A C} (select : A → B) (fleet : B → Component A C)
    (law : ∀ worker, Refines (fleet worker) model) :
    Refines (place select fleet) model :=
  fun x ready => law (select x) x ready

theorem nested {model : Component A D} (outer : A → B)
    (inner : B → A → C) (fleet : B → C → Component A D)
    (law : ∀ group worker, Refines (fleet group worker) model) :
    Refines (place outer (fun group => place (inner group) (fleet group))) model :=
  distribute outer _ (fun group => distribute (inner group) _ (law group))

end Context
