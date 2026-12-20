"""A small shape-sensitive oracle catches differences hidden by easy token samples."""

import asyncio
import unittest
from importlib.util import find_spec
from types import SimpleNamespace

from verified_serving.library import Catalog, Invalid
from verified_serving.providers.models import example, tiny, wrap
from verified_serving.runtime.contract import Invocation, Ticket
from verified_serving.runtime.fleet import Fleet


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class CallOrdering(unittest.TestCase):
    def test_prefill_shape_decode_grants_and_state_replay(self):
        import torch

        from verified_serving.providers.cached import CachedStep
        from verified_serving.providers.causal import CausalStep

        class Sensitive(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.target = example().inner

            def forward(self, input_ids, past_key_values=None, use_cache=True):
                # Match only a whole three-token prefill or one-token decode.
                # An accidental block call, chunk append or replay of a single
                # combined history must produce a different greedy decision.
                size = input_ids.shape[1]
                good = size == (3 if past_key_values is None else 1)
                output = self.target(
                    input_ids=input_ids, past_key_values=past_key_values, use_cache=use_cache
                )
                scores = torch.zeros_like(output.logits)
                scores[:, :, 42 if good else 7] = 1
                return SimpleNamespace(logits=scores, past_key_values=output.past_key_values)

        def build(kind):
            options = dict(
                name="sensitive",
                revision="v1",
                vocabulary=64,
                context=24,
                capacity=1,
                drafter=lambda tokens, n: (42,) * n,
                width=4,
            )
            model = wrap(Sensitive())
            if kind == "prefix":
                return CausalStep(model, **options)
            return CachedStep(model, transfer=kind, **options)

        async def check(kind):
            provider = build(kind)

            async def issue(previous, offset, prompt, grant):
                item = Invocation(Ticket(1, 0, 0, offset), previous, prompt, grant, frozenset())
                return (await provider.step((item,)))[0]

            first = await issue(None, 0, (1,), 0)
            second = await issue(first.state, 1, (2, 3), 0)
            self.assertEqual(second.state.next_token, 42)
            verified = await issue(second.state, 3, (), 5)
            self.assertEqual(verified.tokens, (42,) * 5)
            self.assertEqual(verified.state.prompt_length, 3)
            data = await provider.export(verified.state)
            restored = await provider.restore(data, 8)
            self.assertEqual(restored.next_token, 42)
            self.assertEqual(restored.prompt_length, 3)
            again = await issue(restored, 8, (), 4)
            self.assertEqual(again.tokens, (42,) * 4)
            damaged = data[:4] + bytes(4) + data[8:]
            with self.assertRaisesRegex(Invalid, "original prompt length"):
                await provider.restore(damaged, 8)
            for state in (first.state, second.state, verified.state, restored, again.state):
                provider.release(state)
            self.assertFalse(provider.live)

        for mode in ("prefix", "copy", "reconstruct"):
            with self.subTest(mode=mode):
                asyncio.run(check(mode))

    def test_recomputation_is_a_different_observation_contract(self):
        raw = tiny(cache="uncached")
        cached = tiny(cache="reconstruct")
        self.assertNotEqual(raw.contract.service_id, cached.contract.service_id)
        self.assertNotEqual(raw.contract.wire_id, cached.contract.wire_id)
        with self.assertRaisesRegex(Invalid, "Incompatible replica"):
            Fleet(Catalog.bundled(), [raw, cached])
