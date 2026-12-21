import asyncio
from statistics import median
from time import monotonic_ns as perf_counter_ns

from ..library.data import identity, integer, require
from ..library.tuning import candidates
from . import layout
from .fleet import capabilities
from .installation import execution_id
from .programs import available


async def measure(
    catalog,
    providers,
    plan,
    prompt,
    limit,
    concurrency,
    controller=None,
    private=False,
    *,
    record=None,
    cycle=0,
    execution=None,
):
    async with layout.service(
        catalog, providers, plan, max_requests=concurrency, controller=controller, private=private
    ) as fleet:
        if private:
            await fleet.generate(prompt, limit=limit)
        before = _counters(fleet)
        then = perf_counter_ns()
        outputs = await asyncio.gather(*(fleet.generate(prompt, limit=limit) for _ in range(concurrency)))
        elapsed = perf_counter_ns() - then
        if record is not None:
            record.trial(plan.id, execution, cycle, then, elapsed)
        observed = {k: value - before[k] for k, value in _counters(fleet).items()}
        return outputs, elapsed, observed


def _counters(fleet):
    if hasattr(fleet, "instances"):
        return dict(
            steps=sum(i.steps for i in fleet.instances),
            rows=sum(i.rows for i in fleet.instances),
            prompt_rows=sum(i.prompt_rows for i in fleet.instances),
            transfers=fleet.metrics["transfers"],
            encoded_bytes=fleet.metrics["encoded_bytes"],
            worker_payload_bytes=fleet.metrics["worker_payload_bytes"],
        )
    return dict(
        steps=fleet.metrics["steps"],
        rows=fleet.metrics["rows"],
        prompt_rows=fleet.metrics["prompt_rows"],
        transfers=fleet.metrics["transfers"],
        encoded_bytes=fleet.metrics["encoded_bytes"],
        worker_payload_bytes=fleet.metrics["worker_payload_bytes"],
    )


async def compare(
    catalog,
    providers,
    baseline,
    prompt,
    limit,
    concurrency,
    trials,
    max_plans,
    *,
    locks=(),
    controller=None,
    private=False,
    challenger=None,
    configured=None,
    record=None,
):
    integer(concurrency, minimum=1, maximum=65536)
    integer(max_plans, minimum=1, maximum=256)
    integer(trials, minimum=1, maximum=1000)
    context = capabilities(providers, private=private)
    baseline = baseline.restrict(locks)
    if configured is not None:
        require(0 < len(configured) <= max_plans and configured[0] == baseline, "Invalid deployment grid")
        selected = [p.refinement(baseline) for p in configured]
    elif challenger is None:
        selected = candidates(
            catalog.search(),
            baseline,
            context=context,
            limit=max_plans,
            locks=locks,
            eligible=lambda family: available(controller, family),
        )
    else:
        require(max_plans >= 2, "The comparison needs two plans")
        selected = (baseline, challenger.refinement(baseline))
    plans = {p.id: p for p in selected}
    samples = {key: [] for key in plans}
    counters = {key: [] for key in plans}
    order = list(plans)
    reference = None
    execution = execution_id(providers, controller=controller, private=private)
    for cycle in range(trials + 1):
        for key in order:
            outputs, ns, observed = await measure(
                catalog,
                providers,
                plans[key],
                prompt,
                limit,
                concurrency,
                controller,
                private,
                record=record,
                cycle=cycle,
                execution=execution,
            )
            if reference is None:
                reference = outputs
            require(outputs == reference, "Output disagreement on the benchmark workload")
            if cycle:
                samples[key].append(ns)
                counters[key].append(observed)
        order = order[1:] + order[:1]
    require(
        execution == execution_id(providers, controller=controller, private=private),
        "Execution binding changed during measurement",
    )
    rows = []
    for key, times in samples.items():
        duration = median(times)
        rows.append(
            dict(
                plan=key,
                locks=list(plans[key].locks),
                **(dict(regions=plans[key].describe()["regions"]) if plans[key].regions else {}),
                samples_ns=times,
                counters=counters[key],
                median_ns=duration,
                tokens_per_second=sum(map(len, reference)) * 1e9 / duration,
                choices=[choice.describe() for choice in plans[key].choices],
            )
        )
    return dict(
        snapshot=catalog.id,
        execution=execution,
        contract=providers[0].contract.id,
        baseline=baseline.id,
        targets=[p.device for p in providers],
        concurrency=concurrency,
        prompt=identity(prompt),
        prompt_length=len(prompt),
        generated=sum(map(len, reference)),
        output=identity(reference),
        tokens=limit,
        trials=trials,
        warm_identical_prompt=private,
        scope="sampled end-to-end run",
        fastest_sampled=min(rows, key=lambda r: r["median_ns"])["plan"],
        results=rows,
    )
