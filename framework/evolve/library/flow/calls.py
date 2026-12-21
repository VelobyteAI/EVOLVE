from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from ..data import Invalid, require
from .infer import check_arg
from .types import has_handle


@dataclass(frozen=True, slots=True)
class ProgramCheck:
    used_params: frozenset
    used_caps: frozenset
    used_effects: frozenset
    used_children: frozenset
    guaranteed_emits: frozenset
    has_service_loop: bool
    productive: bool


def collect_calls(stmts, out):
    for stmt in stmts:
        kind = stmt[0]
        if kind == "call":
            out.add(stmt[1])
        elif kind in ("if", "match_option"):
            collect_calls(stmt[-2], out)
            collect_calls(stmt[-1], out)
        elif kind in ("loop", "service_loop", "drain"):
            collect_calls(stmt[-1], out)


def function_order(spec):
    graph = {}
    for fname, fn in spec.functions.items():
        deps = set()
        collect_calls(fn.body, deps)
        graph[fname] = sorted(d for d in deps if d in spec.functions)
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise Invalid("Recursive helper functions are forbidden") from exc
    roots = set()
    collect_calls(spec.body, roots)
    reachable = {d for d in roots if d in spec.functions}
    pending = list(reachable)
    while pending:
        for dep in graph[pending.pop()]:
            if dep not in reachable:
                reachable.add(dep)
                pending.append(dep)
    require(reachable == set(spec.functions), "Unreachable helper function")
    return order


def check_invoke(checker, stmt, env, live, facts):
    kind, target, args, out = stmt
    if kind == "cap":
        prim = checker.basis.primitive(target)
        require(prim.capability is not None, f"Primitive {target!r} has no capability signature")
        require(prim.needs <= facts, f"Missing capability premise for {target!r}")
        cap = prim.capability
        require(
            cap.effect != "wait" or checker.in_service_loop,
            "wait capability only permitted inside service_loop",
        )
        in_pairs, out_ty = cap.inputs, cap.output
        checker.used_caps.add(target)
        checker.used_effects.add(cap.effect)
        facts.update(prim.emits)
        prod = cap.effect in ("step", "commit", "release")
    elif target in checker.spec.functions:
        fn = checker.spec.functions[target]
        in_pairs = tuple((k, ["move", v] if has_handle(v) else v) for k, v in fn.inputs.items())
        out_ty = fn.output
        facts.update(checker.fn_emits[target])
        prod = checker.fn_productive[target]
    else:
        require(target in checker.children, f"Unknown call target {target!r}")
        child = checker.children[target]
        require(
            child.needs <= facts,
            f"Missing premise for child {target!r}: {sorted(child.needs - facts)}",
        )
        prog = child.program
        require(prog is not None and prog.mode == "batch", "Can only call batch sub-constructions")
        in_pairs = tuple((k, ["move", v] if has_handle(v) else v) for k, v in prog.inputs.items())
        out_ty = prog.output
        checker.used_children.add(target)
        checker.used_caps.update(prog.summary.used_caps)
        checker.used_effects.update(prog.summary.used_effects)
        facts.update(child.emits)
        prod = prog.summary.productive
    require(args.keys() == {k for k, _ in in_pairs}, f"Wrong arguments for {target!r}")
    borrowed = set()
    for arg_name, arg_ty in in_pairs:
        check_arg(checker, args[arg_name], arg_ty, env, live, borrowed)
    if out_ty == "unit":
        require(out is None, f"Unit target {target!r} cannot bind output")
    else:
        require(out is not None, f"Missing output variable for {target!r}")
        checker._bind(out, out_ty, env, live)
    return prod
