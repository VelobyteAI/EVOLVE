from .flow_solver import Aff

MAX_INT = 2**53 - 1
OUTCOME_CTOR = {
    "stop": "Program.ServiceOutcome.stop",
    "progress": "Program.ServiceOutcome.progress",
    "waitReady": "Program.ServiceOutcome.waitReady",
    "internal": "Program.ServiceOutcome.internal",
}


def _nat_list(values, number):
    return "[" + ", ".join(number(v) for v in values) + "]"


def _render_aff(aff, atom_env):
    parts = []
    if aff.const or not aff.terms:
        parts.append(f"({aff.const} : Int)")
    for atom, coeff in aff.terms:
        var = atom_env[atom]
        if coeff == 1:
            parts.append(var)
        elif coeff == -1:
            parts.append(f"(-{var})")
        else:
            parts.append(f"({coeff} * {var})")
    expr = parts[0]
    for part in parts[1:]:
        expr = f"({expr} + {part})"
    return expr


def _render_rel(op, left, right, atom_env):
    sym = {"le": "≤", "lt": "<", "eq": "=", "ne": "≠"}[op]
    return f"({_render_aff(left, atom_env)} {sym} {_render_aff(right, atom_env)})"


def _build_env(family, atoms, emit):
    param_env = emit._env(family.domain)
    uses_params = any(a[0] == "param" for a in atoms)
    atom_env = {}
    assumes = []
    binders = []
    if uses_params:
        for name, pname in param_env.items():
            atom_env[("param", name)] = pname
            binders.append(f"({pname} : Int)")
        assumes.extend(emit.conditions(family.domain, param_env))
    idx = 0
    for atom in atoms:
        if atom[0] == "param":
            if atom not in atom_env:
                pname = param_env[atom[1]]
                atom_env[atom] = pname
                binders.append(f"({pname} : Int)")
        else:
            vname = f"v{idx}"
            idx += 1
            atom_env[atom] = vname
            binders.append(f"({vname} : Int)")
    return atom_env, param_env, binders, assumes, uses_params


def _theorem(name, binders, assumes, conclusion):
    head = " ".join(binders)
    sig = f"theorem {name}" + (f" {head}" if head else "")
    body = " →\n    ".join([*assumes, conclusion])
    return f"{sig} :\n    {body} := by\n  intros\n  omega\n"


def emit_lean(family, analysis, emit):
    label = family.id[7:]
    number = emit.number
    allowed_trans = _nat_list(analysis.pattern, number)
    allowed_needs = _nat_list(analysis.needs, number)
    cap_entries = ", ".join(
        f"⟨{number(c.name)}, {number(c.transition)}, {_nat_list(c.needs, number)}, {number(c.effect)}⟩"
        for c in analysis.caps
    )
    yield f"def caps_spec_{label} : List Program.CapSpec := [{cap_entries}]\n"
    yield (
        f"theorem caps_{label} :\n"
        f"    Program.capsValid {allowed_trans} {allowed_needs} caps_spec_{label} = true := by decide\n"
    )
    yield (
        f"theorem caps_ok_{label} :\n"
        f"    ∀ c ∈ caps_spec_{label}, c.transition ∈ {allowed_trans} ∧ ∀ n ∈ c.needs, n ∈ {allowed_needs} :=\n"
        f"  Program.capsValid_sound caps_{label}\n"
    )
    yield (
        f"theorem handles_clean_{label} :\n"
        f"    Program.balanced ⟨0, 0, 0, 0⟩ ∧\n"
        f"    (∀ h : Program.HandleLedger, Program.balanced h → h.localLive = 0 → h.stateLive = 0 → h.consumed = h.acquired) :=\n"
        f"  ⟨Program.init_balanced 0, fun _ inv hl hs => Program.return_clean inv hl hs⟩\n"
    )

    for idx, (reg, aff) in enumerate(analysis.init_bounds):
        if aff is None:
            continue
        atoms = tuple(sorted({a for a, _ in aff.terms}))
        atom_env, _, binders, assumes, _ = _build_env(family, atoms, emit)
        term = _render_aff(aff, atom_env)
        yield _theorem(f"init_{label}_{idx}", binders, assumes, f"(-{MAX_INT} ≤ {term} ∧ {term} ≤ {MAX_INT})")

    for idx, g in enumerate(analysis.guards):
        atom_env, _, binders, assumes, _ = _build_env(family, g.atoms, emit)
        prem = [*assumes, *(_render_rel(op, l, r, atom_env) for op, l, r in g.premises)]
        conc = " ∧ ".join(_render_rel(op, l, r, atom_env) for op, l, r in g.goals)
        yield _theorem(f"guard_{label}_{idx}", binders, prem, conc)

    for idx, lp in enumerate(analysis.loops):
        atom_env, _, binders, assumes, _ = _build_env(family, lp.limit_atoms, emit)
        prem = [*assumes, *(_render_rel(op, l, r, atom_env) for op, l, r in lp.limit_premises)]
        lim_term = _render_aff(lp.limit, atom_env)
        yield _theorem(f"loop_limit_{label}_{idx}", binders, prem, f"(0 ≤ {lim_term} ∧ {lim_term} ≤ 10000)")
        for pidx, path in enumerate(lp.paths):
            p_env, _, p_binders, p_assumes, _ = _build_env(family, path.atoms, emit)
            p_prem = [*p_assumes, *(_render_rel(op, l, r, p_env) for op, l, r in path.premises)]
            mb = _render_aff(path.measure_before, p_env)
            ma = _render_aff(path.measure_after, p_env)
            conc = f"(0 ≤ {mb} ∧ {ma} < {mb} ∧ 0 ≤ {ma})"
            yield _theorem(f"loop_step_{label}_{idx}_{pidx}", p_binders, p_prem, conc)
        yield (
            f"theorem loop_terminates_{label}_{idx} {{S : Type}} (inv : S → Prop) (measure : S → Nat)\n"
            f"    (step : S → Bool × S)\n"
            f"    (dec : ∀ s, inv s → (step s).1 = false → inv (step s).2 ∧ measure (step s).2 < measure s)\n"
            f"    (fuel : Nat) (s : S) (hs : inv s) (bounded : measure s < fuel) :\n"
            f"    (Program.execLoop step fuel s).2.2 = true :=\n"
            f"  Program.execLoop_breaks inv measure step dec fuel s hs bounded\n"
        )

    for idx, srv in enumerate(analysis.services):
        atom_env, param_env, binders, assumes, uses_params = _build_env(family, srv.idle_atoms, emit)
        prem = [*assumes, *(_render_rel(op, l, r, atom_env) for op, l, r in srv.idle_premises)]
        idle_term = _render_aff(srv.max_idle, atom_env)
        yield _theorem(f"service_idle_{label}_{idx}", binders, prem, f"(1 ≤ {idle_term} ∧ {idle_term} ≤ 64)")
        out_list = "[" + ", ".join(OUTCOME_CTOR[o] for o in srv.outcomes) + "]"
        head = " ".join(binders)
        sig = f"theorem service_liveness_{label}_{idx}" + (f" {head}" if head else "")
        args = [
            *(param_env.values() if uses_params else ()),
            *(atom_env[a] for a in srv.idle_atoms if a[0] != "param"),
        ]
        if prem:
            hyp_names = [f"h{k}" for k in range(len(prem))]
            idle_proof = " ".join([f"service_idle_{label}_{idx}", *args, *hyp_names])
            live_call = (
                f"by\n  intro {' '.join(hyp_names)}\n"
                f"  have hIdle := {idle_proof}\n"
                f"  exact Program.idle_bounded (Int.toNat {idle_term}) (by omega) {out_list} (by decide) (by decide) (by decide)\n"
            )
            prem_str = " →\n    ".join(prem) + " →\n    "
        else:
            idle_proof = " ".join([f"service_idle_{label}_{idx}", *args])
            prem_str = ""
            live_call = (
                f"Program.idle_bounded (Int.toNat {idle_term}) (by have hIdle := {idle_proof}; omega) "
                f"{out_list} (by decide) (by decide) (by decide)\n"
            )
        conc = (
            f"(1 ≤ Int.toNat {idle_term} ∧ Int.toNat {idle_term} ≤ 64 ∧\n"
            f"    (∀ o ∈ {out_list}, o = Program.ServiceOutcome.stop ∨ o = Program.ServiceOutcome.progress ∨ o = Program.ServiceOutcome.waitReady) ∧\n"
            f"    Program.ServiceOutcome.progress ∈ {out_list} ∧ Program.ServiceOutcome.stop ∈ {out_list})"
        )
        yield f"{sig} :\n    {prem_str}{conc} :=\n  {live_call}"

    yield from _emit_context_bridge(family, analysis, label, allowed_trans, allowed_needs, number)


def _emit_context_bridge(family, analysis, label, allowed_trans, allowed_needs, number):
    prog_id = number(family.program.fingerprint)
    cap_map = {c.name: c for c in analysis.caps}
    child_comps = []
    for cidx, child in enumerate(analysis.children):
        entries = ", ".join(
            f"⟨{number(cname)}, {number(cap_map[cname].transition)}, {_nat_list(cap_map[cname].needs, number)}, {number(cap_map[cname].effect)}⟩"
            for cname in child.used_caps
        )
        yield f"def child_caps_{label}_{cidx} : List Program.CapSpec := [{entries}]\n"
        yield (
            f"theorem child_caps_ok_{label}_{cidx} :\n"
            f"    Program.capsValid {allowed_trans} {allowed_needs} child_caps_{label}_{cidx} = true := by decide\n"
        )
        cname = f"child_comp_{label}_{cidx}"
        child_comps.append(cname)
        yield (
            f"def {cname} : Context.Component Nat Nat where\n"
            f"  accepts _ := Program.capsValid {allowed_trans} {allowed_needs} child_caps_{label}_{cidx} = true\n"
            f"  returns a b := b = a\n"
            f"  progress a _ := ⟨a, rfl⟩\n"
        )
    if child_comps:
        chain_comp = child_comps[0]
        chain_proof = f"(Context.Realization.leaf (Context.reflexive {child_comps[0]}))"
        for cname in child_comps[1:]:
            chain_comp = f"(Context.link {chain_comp} {cname})"
            chain_proof = f"(Context.Realization.sequence {chain_proof} (Context.Realization.leaf (Context.reflexive {cname})))"
        yield (
            f"theorem composed_children_{label} : Context.Refines {chain_comp} {chain_comp} :=\n"
            f"  Context.sound {chain_proof}\n"
        )

    yield (
        f"def step_{label} (x : Nat × Nat) : Context.Commit Nat Nat Nat :=\n"
        f"  ⟨x.1 + 1, x.1, {prog_id}, x.2 - 1⟩\n"
    )
    yield (
        f"def machine_{label} : Context.Machine Nat Nat Nat where\n"
        f"  accepts x := 0 < x.2 ∧ Program.capsValid {allowed_trans} {allowed_needs} caps_spec_{label} = true\n"
        f"  returns x out := out = step_{label} x\n"
        f"  progress x _ := ⟨step_{label} x, rfl⟩\n"
    )
    yield (
        f"theorem continues_{label} : Context.Continues machine_{label} := by\n"
        f"  intro _ n out hn _ hret\n"
        f"  subst hret\n"
        f"  exact ⟨Nat.sub_lt hn Nat.zero_lt_one, fun hpos => ⟨hpos, caps_{label}⟩⟩\n"
    )
    yield (
        f"theorem sim_{label} (start n : Nat) (work : 0 < n) :\n"
        f"    ∃ xs final, Context.Run machine_{label} start n xs final ∧\n"
        f"      xs ≠ [] ∧ xs.length ≤ n := by\n"
        f"  obtain ⟨xs, final, hrun, _, hne, hlen, _, _⟩ :=\n"
        f"    Context.end_to_end (Context.Realization.leaf (Context.reflexive _)) (Context.unchanged _) continues_{label}\n"
        f"      (fun _ _ _ _ ha hb => ha.trans hb.symm) start n work ⟨work, caps_{label}⟩\n"
        f"  exact ⟨xs, final, hrun, hne, hlen⟩\n"
    )
