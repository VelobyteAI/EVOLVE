"""A hardware-independent resource witness for the stock prefill implementation."""

from .data import require


def validate(old, new, workload):
    require(set(workload) == {"batch", "prompt"}, "Specify batch and prompt dimensions")
    require(workload["batch"] <= 65536 and workload["prompt"] < 2**24, "Infeasible workload")
    for plan in (old, new):
        require(len(plan) == 1 and plan[0]["op"] == "ingest", "Expected the stock prefill region")
    prompt = workload["prompt"]

    def calls(plan):
        chunk = plan[0]["args"]["tokens"]
        return (prompt + chunk - 1) // chunk

    require(calls(new) < calls(old), "Prompt step count did not decrease")


def proof(family, trial, baseline, render, number):
    # Re-evaluate the chosen coordinates from the original expressions in Lean.
    def steps(entry, args):
        point = entry.domain.bind(args)
        env = {k: f"({number(v)} : Int)" for k, v in point.items()}
        term = render(entry.calls[0].args["tokens"], env)
        return f"Calls.steps {batch} {prompt} (Int.toNat {term})"

    batch, prompt = (trial["workload"][k] for k in ("batch", "prompt"))
    old = steps(baseline, trial["baseline_parameters"])
    new = steps(family, trial["parameters"])
    return f"theorem steps_{family.id[7:]} : {new} < {old} := by decide\n"
