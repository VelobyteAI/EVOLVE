from dataclasses import dataclass

from ..library.algorithm import BOUND
from ..library.data import fields, identity, integer, require


@dataclass(frozen=True, slots=True)
class Witness:
    inputs: tuple
    result: int

    def law(self, names):
        terms = [f"({name} ≡ {value})" for name, value in zip(names, self.inputs, strict=True)]
        return " → ".join([*terms, f"(result ≡ {self.result})"])


def effects(family, trial, rows, definition, helpers):
    from ..library.scalar import evaluate

    point = family.domain.bind(trial["parameters"])
    algo = family.calls[0].algorithm
    for key, param in family.domain.parameters.items():
        args = family.calls[0].args
        uses = [k for k in algo.inputs if key in args["@" + k].variables]
        if not uses:
            continue
        found = False
        for value in dict.fromkeys((param.values[0], param.values[-1], *param.values[:8])):
            if value == point[key]:
                continue
            other = dict(point, **{key: value})
            if not all(c.value(other) for c in family.domain.conditions):
                continue
            params = family.bind(other)[0]["args"]
            budget = params.get("tokens", params.get("quantum", rows[0].inputs[1]))
            if budget != rows[0].inputs[1]:
                continue
            for row in rows[:2]:
                inputs = (*row.inputs[:4], *algo.values(params))
                result = evaluate(definition, helpers, inputs)
                if result != row.result:
                    rows.append(Witness(inputs, result))
                    found = True
                    break
            if found:
                break
        require(found, f"Show a decision that changes with {key}")


def examples(family, trial):
    from ..library.scalar import analyze, evaluate

    require(
        len(family.calls) == 1 and family.calls[0].algorithm is not None,
        "An adaptive trial must bind a single program",
    )
    algo = family.calls[0].algorithm
    params = family.bind(trial["parameters"])[0]["args"]
    definition, helpers = analyze(algo, BOUND)
    data = fields(
        trial["workload"], ("remaining", "position", "first", "second", "first_result", "second_result")
    )
    bound = integer(data["remaining"], minimum=1, maximum=2**24 - 1)
    pos = integer(data["position"], minimum=1, maximum=2**24 - 1)
    static = params.get("tokens", params.get("quantum", bound))
    if family.pattern[0] in ("route", "handoff"):
        integer(bound, minimum=2, maximum=4095 if family.pattern[0] == "handoff" else 4096)
    else:
        require(pos + bound <= 2**24, "Witness is outside the supported context")
    require(
        data["first"] < data["second"] and data["first_result"] != data["second_result"],
        "Provide two distinguishable operating points",
    )
    require(params.get("mode") != "direct", "The witness must be reachable by a batched request")
    rows = []
    for k in ("first", "second"):
        pressure = integer(data[k], minimum=1, maximum=65536)
        count = integer(data[k + "_result"], minimum=1, maximum=min(static, bound))
        inputs = (bound, static, pressure, pos, *algo.values(params))
        require(evaluate(definition, helpers, inputs) == count, "Incorrect adaptive witness")
        rows.append(Witness(inputs, count))
    effects(family, trial, rows, definition, helpers)
    return tuple(rows)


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
