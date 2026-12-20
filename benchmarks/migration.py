"""Measure actual transferred state for two pinned, local worker processes."""

import asyncio
import json
import os
from contextlib import nullcontext

import torch

from verified_serving.library import PIPELINE, Catalog
from verified_serving.providers.models import tiny
from verified_serving.runtime.controller import Rattle
from verified_serving.runtime.fleet import Fleet, capabilities
from verified_serving.runtime.remote import process


async def verify():
    if not torch.cuda.is_available():
        raise SystemExit("A CUDA device is required to measure CPU to CUDA transfers")
    library = Catalog.bundled()
    search = library.search()
    inputs = [(1, 2, 3, 4, 5, 6, 7, 8) * 8, (9, 11, 23, 18) * 10, (17, 29, 40, 21, 13) * 9, (9,) * 13]
    async with Fleet(library, [tiny(cache="prefix")]) as ref:
        expected = [await ref.generate(prompt, limit=10) for prompt in inputs]
    shared = ["--model", "tiny-llama", "--cache", "copy"]
    path = os.environ.get("VS_CONTROLLER")
    async with (
        Rattle(path) if path else nullcontext(None) as policy,
        process(*shared, "--device", "cpu", "--capacity", "2", "--drafter", "ngram") as cpu,
        process(
            *shared,
            "--device",
            "cuda",
            "--capacity",
            "1",
            "--draft-model",
            "tiny-llama",
            "--draft-device",
            "cpu",
        ) as gpu,
    ):
        print(
            json.dumps(
                dict(
                    cpu=cpu.device,
                    gpu=gpu.device,
                    wire_id=cpu.contract.wire_id,
                    snapshot=library.id,
                    requests=len(inputs),
                    output_tokens=10 * len(inputs),
                )
            )
        )
        for mode in ("raw", "zlib"):
            choices = [
                search.choice("placement"),
                search.choice("prefill.fixed"),
                search.choice("migrate", {"encoding": mode}),
                search.choice("generation"),
            ]
            plan = search.compose(PIPELINE, choices, context=capabilities([cpu, gpu]))
            async with Fleet(library, [cpu, gpu], plan, controller=policy) as fleet:
                result = await asyncio.gather(*(fleet.generate(prompt, limit=10) for prompt in inputs))
                assert result == expected, (result, expected)
                print(
                    json.dumps(
                        dict(
                            encoding=mode,
                            metrics=dict(fleet.metrics),
                            steps=[i.steps for i in fleet.instances],
                            tokens_match=True,
                            policy_checks_cumulative=policy.checked if policy else None,
                        )
                    )
                )
                assert fleet.metrics["transfers"] == len(inputs)
            assert await cpu.barrier() == 0 and await gpu.barrier() == 0


if __name__ == "__main__":
    asyncio.run(verify())
