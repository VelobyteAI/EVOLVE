"""Compare a trusted local Transformers installation with the target's greedy generate."""

import argparse
import asyncio
import json
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter_ns

import torch
from transformers import GenerationConfig

from verified_serving.library import Catalog
from verified_serving.library.data import identity, integer, require
from verified_serving.protocol.codec import Local
from verified_serving.providers.models import from_transformers
from verified_serving.providers.neural import proposer
from verified_serving.runtime.controller import Rattle
from verified_serving.runtime.fleet import Fleet
from verified_serving.runtime.installation import execution_id

EXAMPLES = [
    "Reply with the number two.",
    "Which continent is Brazil in? Answer with its name.",
    "Write the first six positive integers in order.",
]


def direct(target, codec, prompt, limit):
    """No drafter, no serving loop. Use the same tokenizer, weights and EOS policy."""
    ids = torch.tensor([prompt], device=target.device, dtype=torch.long)
    options = GenerationConfig(
        max_new_tokens=limit,
        do_sample=False,
        use_cache=True,
        eos_token_id=list(codec.eos) or None,
        pad_token_id=codec.eos[0] if codec.eos else 0,
    )
    with torch.inference_mode():
        output = target.module.inner.generate(
            ids, attention_mask=torch.ones_like(ids), generation_config=options
        )
        return tuple(output[0, len(prompt) :].cpu().tolist())


async def run(args):
    require(args.model.is_dir(), "Select installed weights")
    require(not args.draft_model or args.draft_model.is_dir(), "Select an installed draft model")
    texts = json.loads(args.prompts.read_text()) if args.prompts else EXAMPLES
    require(
        type(texts) is list and texts and all(type(x) is str for x in texts),
        "Supply a JSON array of prompts",
    )
    integer(args.limit, minimum=1)
    draft = (
        proposer(args.draft_model, device=args.draft_device or args.device) if args.draft_model else "none"
    )
    target = from_transformers(
        args.model,
        context=args.context,
        capacity=1,
        device=args.device,
        cache=args.cache,
        width=args.width if args.draft_model else 0,
        drafter=draft,
    )
    codec = Local(args.tokenizer or args.model, target.contract, allow_padding=args.allow_padded_vocabulary)
    library = Catalog.bundled()
    valid = True
    async with (
        Rattle(args.controller) if args.controller else nullcontext(None) as policy,
        Fleet(library, [target], controller=policy) as fleet,
    ):
        print(
            json.dumps(
                dict(
                    contract=target.contract.id,
                    tokenizer=codec.id,
                    plan=fleet.plan.id,
                    execution=execution_id([target], controller=policy),
                    snapshot=library.id,
                    device=target.device,
                    context=target.contract.context,
                )
            ),
            flush=True,
        )
        for i, text in enumerate(texts):
            prompt = codec.encode([dict(role="user", content=text)], True)
            require(0 < len(prompt) <= target.contract.context - args.limit, "Trial exceeds model context")
            start = perf_counter_ns()
            expected = direct(target, codec, prompt, args.limit)
            baseline_ns = perf_counter_ns() - start
            accepted, proposed = target.accepted, target.proposed
            start = perf_counter_ns()
            observed = await fleet.generate(prompt, limit=args.limit, stop=codec.eos)
            duration = perf_counter_ns() - start
            stream = codec.stream()
            decoded = "".join(stream(token) for token in (*observed, None))
            require(
                decoded == codec.backend.decode(list(observed), skip_special_tokens=True),
                "Decode disagreement",
            )
            equal = expected == observed
            valid &= equal
            print(
                json.dumps(
                    dict(
                        example=i,
                        prompt=identity(prompt),
                        output=identity(observed),
                        expected=identity(expected),
                        equal=equal,
                        prompt_tokens=len(prompt),
                        generated=len(observed),
                        accepted=target.accepted - accepted,
                        proposed=target.proposed - proposed,
                        direct_ns=baseline_ns,
                        served_ns=duration,
                        policy_checks_cumulative=policy.checked if policy else None,
                    )
                ),
                flush=True,
            )
    if not valid:
        raise SystemExit("A greedy answer differed. Do not qualify this installation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path)
    parser.add_argument("--draft-model", type=Path)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--draft-device")
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--context", type=int)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--allow-padded-vocabulary", action="store_true")
    parser.add_argument("--cache", choices=["prefix", "copy", "reconstruct"], default="reconstruct")
    parser.add_argument("--controller")
    parser.add_argument("--prompts", type=Path)
    asyncio.run(run(parser.parse_args()))
