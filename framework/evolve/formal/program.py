from dataclasses import dataclass

from ..library.algorithm import BOUND
from ..library.data import Invalid, fields, identity, integer, require


@dataclass(frozen=True, slots=True)
class Witness:
    inputs: tuple
    result: int

    def law(self, names):
        terms = [f"({name} ≡ {value})" for name, value in zip(names, self.inputs, strict=True)]
        return " → ".join([*terms, f"(result ≡ {self.result})"])


def _points(workload):
    if "points" in workload:
        data = fields(workload, ("points",), ("alternatives",))
        table = data["points"]
        require(type(table) is list and 2 <= len(table) <= 16, "Supply two to sixteen operating points")
        return [fields(p, ("remaining", "position", "pressure", "result")) for p in table]
    data = fields(workload, ("remaining", "position", "first", "second", "first_result", "second_result"))
    a, b = (integer(data[k], minimum=1, maximum=65536) for k in ("first", "second"))
    require(
        a < b and data["first_result"] != data["second_result"],
        "Provide two distinguishable operating points",
    )
    return [
        dict(
            remaining=data["remaining"],
            position=data["position"],
            pressure=data[k],
            result=data[k + "_result"],
        )
        for k in ("first", "second")
    ]


def _case(family, params, point):
    kind = family.pattern[0]
    bound = integer(point["remaining"], minimum=1, maximum=2**24 - 1)
    pos = integer(point["position"], minimum=1, maximum=2**24 - 1)
    pressure = integer(point["pressure"], minimum=1, maximum=65536)
    budget = params.get("tokens", params.get("quantum", bound))
    if kind in ("route", "handoff"):
        integer(bound, minimum=1, maximum=4095 if kind == "handoff" else 4096)
        baseline = 1
    else:
        require(pos + bound <= 2**24, "Witness is outside the supported context")
        if params.get("mode") == "direct" or "batch.one" in family.needs:
            require(pressure == 1, "Unreachable adaptive witness for a single row")
        baseline = min(bound, budget)
    return (bound, budget, pressure, pos), baseline


def demonstrations(family, trial):
    from ..library.scalar import analyze, evaluate

    require(
        len(family.calls) == 1 and family.calls[0].algorithm is not None,
        "An adaptive trial must bind a single program",
    )
    algo = family.calls[0].algorithm
    point = family.domain.bind(trial["parameters"])
    params = family.bind(point)[0]["args"]
    definition, helpers = analyze(algo, BOUND)
    seen = set()
    groups = {}
    rows = []
    for sample in _points(trial["workload"]):
        base, baseline = _case(family, params, sample)
        require(base not in seen, "Duplicate operating point")
        seen.add(base)
        count = integer(sample["result"], minimum=1, maximum=min(base[:2]))
        inputs = (*base, *algo.values(params))
        require(evaluate(definition, helpers, inputs) == count, "Incorrect adaptive witness")
        groups.setdefault(baseline, set()).add(count)
        rows.append((Witness(inputs, count), point))
    require(any(len(v) > 1 for v in groups.values()), "Show different decisions at the same static grant")
    cases = tuple(rows)
    alternates = trial["workload"].get("alternatives", {})
    require(type(alternates) is dict, "Expected parameter alternatives")
    active = set()
    for key, param in family.domain.parameters.items():
        args = family.calls[0].args
        if not any(key in args["@" + k].variables for k in algo.inputs):
            continue
        active.add(key)
        values = (
            [alternates[key]]
            if key in alternates
            else dict.fromkeys((param.values[0], param.values[-1], *param.values[:8]))
        )
        for value in values:
            if key in alternates:
                family.domain.bind(dict(point, **{key: value}))
            if value == point[key]:
                continue
            other = dict(point, **{key: value})
            if not all(c.value(other) for c in family.domain.conditions):
                continue
            changed = family.bind(other)[0]["args"]
            for row, _ in cases:
                pressure = row.inputs[2]
                if changed.get("mode") == "direct" and pressure > 1:
                    continue
                budget = changed.get("tokens", changed.get("quantum", row.inputs[0]))
                if budget != row.inputs[1]:
                    continue
                inputs = (*row.inputs[:4], *algo.values(changed))
                result = evaluate(definition, helpers, inputs)
                if result != row.result:
                    rows.append((Witness(inputs, result), other))
                    break
            else:
                continue
            break
        else:
            raise Invalid(f"Show a decision that changes with {key}")
    require(alternates.keys() <= active, "Unknown or inactive decision parameter")
    return rows


def examples(family, trial):
    return tuple(row for row, _ in demonstrations(family, trial))


def _function(name, args, body, ensures, *, requires=()):
    signature = ", ".join(f"{k}: u64" for k in args)
    clauses = "".join(f"    requires {{ {law} }}\n" for law in requires)
    clauses += "".join(f"    ensures {{ {law} }}\n" for law in ensures)
    return f"#[total]\nfn {name}({signature}) -> u64\n{clauses}{{\n    {body}\n}}\n"


def _manual(label, body):
    return f"pub {label} {{\U0001d4c1}} : needs.{label}-needs {{\U0001d4c1}}\n{label} = {body}\n"


def emit(algorithm, witnesses=()):
    funcs = ["#![never_panics]\n\nuse std::io;\n"]
    proofs = [
        "from RattleGenerated.Prelude use ThisTarget",
        "mod proofs ⦃this_target : ThisTarget⦄ where",
        "pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic",
    ]
    manual = []
    for label, args, law, body, proof in algorithm.helpers:
        funcs.append(_function(label, args, body, [law]))
        if proof:
            manual.append(_manual(label, proof))
    names = (*BOUND, *algorithm.inputs)
    laws = ["0 < result", "result ≤ remaining", "result ≤ budget"]
    laws.extend(w.law(names) for w in witnesses)
    funcs.append(
        _function(
            "choose", names, algorithm.body, laws, requires=["0 < remaining", "0 < budget", "0 < pressure"]
        )
    )
    if algorithm.proof:
        manual.append(_manual("choose", algorithm.proof))
    if manual:
        proofs.extend(["use Rattle.candidate.crate.needs as needs", "from std.Logic use inl, inr", *manual])
    args = ", ".join(names)
    funcs.append(
        _function(
            "evaluate",
            names,
            "if remaining == 0 || budget == 0 || pressure == 0 { return 0; }\n    choose(" + args + ")",
            [
                "result ≤ remaining",
                "result ≤ budget",
                "0 < remaining → 0 < budget → 0 < pressure → 0 < result",
            ],
        )
    )
    payload = ",\n            ".join(
        f"u64::from_le_bytes(frame[{8 * i}..{8 * (i + 1)}].try_into().unwrap())" for i in range(len(names))
    )
    funcs.append(_DRIVER.replace("SIZE", str(len(names) * 8)).replace("ARGS", payload))
    return "\n".join(funcs), "\n".join(proofs) + "\n"


def source_id(algorithm):
    return identity(emit(algorithm))


_DRIVER = """#[unconfined]
fn main() -> u8 {
    loop {
        let mut frame = [0u8;SIZE];
        let mut offset = 0usize;
        while offset < frame.len() {
            let Ok(n) = io::read(0, &mut frame[offset..]) else {return 1;};
            if n == 0 {
                return if offset == 0 {0} else {2};
            }
            offset += n;
        }
        let value = evaluate(
            ARGS
        ).to_le_bytes();
        let mut bytes = &value[..];
        while bytes.len() > 0 {
            let Ok(n) = io::write(1,bytes) else {return 3;};
            if n == 0 { return 3; }
            bytes = &bytes[n..];
        }
    }
}
"""
