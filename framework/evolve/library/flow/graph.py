from dataclasses import dataclass

from ..data import fields, frozen, identity, reference, require, symbol
from .check import Checker, _param_type
from .syntax import parse_program


@dataclass(frozen=True, slots=True)
class ChildProgram:
    entry: str
    program: object
    bindings: object
    needs: frozenset
    emits: frozenset


@dataclass(frozen=True, slots=True)
class Program:
    spec: object
    summary: object
    children: object
    fingerprint: str
    contract: str

    @property
    def mode(self):
        return self.spec.mode

    @property
    def inputs(self):
        return self.spec.inputs

    @property
    def output(self):
        return self.spec.output

    def describe(self):
        return dict(
            mode=self.spec.mode,
            contract=self.contract,
            inputs=dict(self.spec.inputs),
            output=self.spec.output,
            capabilities=sorted(self.summary.used_caps),
            effects=sorted(self.summary.used_effects),
            registers=len(self.spec.state),
            functions=len(self.spec.functions),
            children=sorted(self.children),
            bindings={
                alias: dict(
                    entry=child.entry,
                    definition=child.program.fingerprint,
                    requires=sorted(child.needs),
                    produces=sorted(child.emits),
                    args={k: v.encode() for k, v in child.bindings.items()},
                )
                for alias, child in sorted(self.children.items())
            },
            definition=self.fingerprint,
        )


def build(raw, domain, basis, previous, bind, needs, produces=frozenset()):
    plan = raw["plan"]
    raw_prog = fields(plan[-1], ("program",))["program"]
    require(type(raw_prog) is dict, "Expected a program object")
    spec = parse_program(raw_prog)
    children = {}
    deps = []
    for step in plan[:-1]:
        fields(step, ("as", "use", "args"))
        alias = symbol(step["as"])
        require(alias not in children and alias not in spec.functions, f"Duplicate child alias {alias!r}")
        ref = reference(step["use"])
        require(ref in previous, "Missing sub-construction dependency")
        child = previous[ref]
        require(child.program is not None, "Expected a construction program dependency")
        if child.program.summary.used_caps:
            require(child.program.contract == basis.id, "Child capability contract mismatch")
        require(
            basis.environment(child.needs) <= needs,
            "Child ambient requirements exceed parent scope",
        )
        args = bind(domain, child.domain, step["args"])
        children[alias] = ChildProgram(ref, child.program, args, child.needs, child.emits)
        deps.append(ref)
    child_params = {
        v for child in children.values() for term in child.bindings.values() for v in term.variables
    }
    summary = Checker(spec, domain, basis, children, frozenset(needs), child_params).verify()
    protected_emits = {f for p in basis.primitives.values() for f in p.emits}
    require(
        (produces & protected_emits) <= summary.guaranteed_emits,
        "Unestablished protected producer fact",
    )
    mark = identity(
        dict(
            contract=basis.id,
            program=raw_prog,
            param_kinds={k: _param_type(p) for k, p in domain.parameters.items()},
            children={
                k: dict(
                    program=v.program.fingerprint,
                    args={ak: av.encode() for ak, av in v.bindings.items()},
                    requires=sorted(v.needs),
                    produces=sorted(v.emits),
                )
                for k, v in sorted(children.items())
            },
        )
    )
    return Program(spec, summary, frozen(children), mark, basis.id), tuple(deps)
