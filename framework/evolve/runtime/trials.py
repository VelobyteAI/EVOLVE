from dataclasses import dataclass

from ..library import PIPELINE
from ..library.data import integer, require
from ..library.index import Binder
from .fleet import capabilities, default_plan


@dataclass(frozen=True, slots=True)
class Trial:
    entry: str
    witness: dict
    baseline: object
    candidate: object
    prompt: tuple[int, ...]
    concurrency: int
    limit: int

    def validate(self, report):
        require(report["baseline"] == self.baseline.id, "Trial changed the baseline")
        require(
            [r["plan"] for r in report["results"]] == [self.baseline.id, self.candidate.id],
            "Trial changed the subject of the comparison",
        )
        result = dict(entry=self.entry, witness=self.witness, observed_prompt_steps=None)
        if self.witness["objective"] == "prompt_steps":
            steps = []
            for row, plan in zip(report["results"], (self.baseline, self.candidate), strict=True):
                chunk = plan.calls[1][1]["tokens"]
                predicted = self.concurrency * ((len(self.prompt) + chunk - 1) // chunk)
                require(
                    all(sample["prompt_rows"] == predicted for sample in row["counters"]),
                    "Observed prefill does not realize the declared row count",
                )
                steps.append(predicted)
            require(steps[1] < steps[0], "Trial did not reduce prompt rows")
            result["observed_prompt_steps"] = steps
        return result


def replace_region(search, plan, entry, values, context):
    family = search.catalog.family(entry)
    start = PIPELINE.index(family.pattern[0])
    stop = start + len(family.pattern)
    require(PIPELINE[start:stop] == family.pattern, "Trial cannot realize this serving boundary")
    require(len(plan.choices) == len(PIPELINE), "Use a plan of individual stages as the trial context")
    selections = list(plan.choices)
    selections[start:stop] = [search.choice(entry, values)]
    return search.compose(PIPELINE, selections, context=context).refinement(plan)


def bind(catalog, providers, entry, *, prompt=None, limit=8, concurrency=None, private=False, budget=65536):
    family = catalog.family(entry)
    witness = catalog.get(family.id).get("trial")
    require(witness, "No declared trial for this entry")
    workload = witness["workload"]
    if witness["objective"] == "adaptive":
        require(
            type(prompt) in (tuple, list) and prompt and concurrency is not None,
            "Choose a prompt and concurrency to measure a decision program",
        )
        batch, length = concurrency, len(prompt)
    else:
        require(set(workload) == {"batch", "prompt"}, "Expected a batch and prompt length for this runner")
        batch, length = workload["batch"], workload["prompt"]
        require(concurrency is None or concurrency == batch, "Concurrency disagrees with the trial")
    spec = providers[0].contract
    integer(batch, minimum=1, maximum=65536)
    integer(limit, minimum=1, maximum=spec.context)
    integer(budget, minimum=1)
    require(length + limit <= spec.context, "Provider context does not fit the trial")
    require(batch * (length + limit) <= budget, "Trial exceeds the operator's per-run token budget")
    if prompt is None:
        prompt = tuple(i % spec.vocabulary for i in range(length))
    else:
        require(len(prompt) == length, "Prompt length disagrees with the trial")
        prompt = tuple(prompt)
    spec.tokens(prompt)
    search = Binder(catalog)
    context = capabilities(providers, private=private)
    initial = default_plan(
        catalog,
        context=context,
        reuse=private and (family.pattern != ("prefill",) or "prefix-owner" in family.needs),
    )
    baseline = replace_region(search, initial, witness["baseline"], witness["baseline_parameters"], context)
    proposed = replace_region(search, initial, family.id, witness["parameters"], context)
    return Trial(family.id, witness, baseline, proposed, prompt, batch, limit)
