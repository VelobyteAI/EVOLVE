import asyncio
import random
import unittest
from importlib.util import find_spec

from tests.test_cli import run
from verified_serving.library import Catalog
from verified_serving.providers.draft import Ngram
from verified_serving.providers.reference import Reference
from verified_serving.runtime.contract import Invocation, Ticket
from verified_serving.runtime.fleet import Fleet, capabilities, default_plan


class Incremental(unittest.TestCase):
    def test_index_is_reconstructable_for_every_prefix(self):
        rng = random.Random(90210)
        for n in (1, 2, 3, 9, 32):
            with self.subTest(order=n):
                predictor = Ngram(n)
                memory, prefix = None, ()
                for _ in range(100):
                    tokens = prefix + tuple(rng.randrange(4) for _ in range(rng.randrange(1, 9)))
                    restored = predictor.extend(None, tokens, 0, 7)
                    current = predictor.extend(memory, tokens, len(prefix), 7)
                    self.assertEqual(current, restored)
                    memory, prefix = current[0], tokens

    def test_controls_share_the_provider_parameter_space(self):
        receipt = run("contract", "--drafter", "ngram", "--parameters", '{"order":7}')
        self.assertEqual(receipt["choice"]["parameters"]["order"], 7)
        self.assertEqual(receipt["contract"]["states"][-1]["transfer"], "reconstruct")
        self.assertIn("order", run("controls", "reference")["current"]["parameters"])


class Stateful(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_tail_never_reaches_next_invocation(self):
        class Adversarial:
            def __init__(self):
                self.snapshots = []

            def extend(self, memory, tokens, start, width):
                if start:
                    if tuple(tokens[:start]) != memory:
                        raise AssertionError("Tentative or foreign history")
                self.snapshots.append((start, tokens))
                h = Reference.fold(0, tokens)
                first = (h * 17 + 11) % 256
                h2 = Reference.fold(h, (first,))
                second = (h2 * 17 + 12) % 256
                return tokens, (first, second, 254, 254)[:width]

        draft = Adversarial()
        catalog = Catalog.bundled()
        source, dest = Reference(drafter=draft), Reference(drafter=Adversarial())
        pool = [source, dest]
        prompt = (1, 4, 7, 10)
        plan = default_plan(catalog, migrate=True, context=capabilities(pool))
        async with Fleet(catalog, [Reference()]) as oracle:
            expected = await oracle.generate(prompt, limit=21)
        async with Fleet(catalog, pool, plan) as fleet:
            self.assertEqual(expected, await fleet.generate(prompt, limit=21))
            self.assertEqual(fleet.metrics["transfers"], 1)
        self.assertGreater(dest.accepted, 1)
        self.assertFalse(source.live or dest.live)
        snapshots = dest.predictor.snapshots
        self.assertEqual(snapshots[0], (0, prompt))
        self.assertEqual(snapshots[1], (len(prompt), prompt + expected[:2]))
        for _, tokens in snapshots:
            self.assertEqual(tokens, (prompt + expected)[: len(tokens)])

    async def test_handles_survive_branching_and_restoration(self):
        ref = Reference(drafter="ngram", order=2)
        prompt = (1, 2, 3, 1, 2)
        row = Invocation(Ticket(1, 0, 0, 0), None, prompt, 0, frozenset())
        state = (await ref.step((row,)))[0].state
        self.assertEqual(state.proposals, (3, 1, 2))
        preserved = state.auxiliary
        issued = Invocation(Ticket(1, 0, 0, 5), state, (), 4, frozenset())
        result = (await ref.step((issued,)))[0]
        self.assertEqual(state.auxiliary, preserved)
        self.assertIsNot(result.state.auxiliary, state.auxiliary)
        restored = await ref.restore(await ref.export(result.state), len(result.state.tokens))
        self.assertEqual(restored.auxiliary, result.state.auxiliary)
        self.assertEqual(restored.proposals, result.state.proposals)
        for handle in (state, result.state, restored):
            ref.release(handle)
        self.assertFalse(ref.live)


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class Neural(unittest.TestCase):
    def test_indexed_predictor_with_live_kv_and_prefix_transfer(self):
        from verified_serving.providers.models import tiny

        async def test():
            catalog = Catalog.bundled()
            prefix = tiny("tiny-llama", drafter="ngram", order=2)
            cached = tiny("tiny-llama", cache="reconstruct", drafter="ngram", order=3)
            workers = [prefix, cached]
            prompt = [4, 5, 6] * 3
            async with Fleet(catalog, [tiny("tiny-llama")]) as baseline:
                expected = await baseline.generate(prompt, limit=10)
            plan = default_plan(catalog, migrate=True, context=capabilities(workers))
            async with Fleet(catalog, workers, plan) as engine:
                outputs = await asyncio.gather(*(engine.generate(prompt, limit=10) for _ in range(4)))
                self.assertEqual(outputs, [expected] * 4)
            self.assertFalse(prefix.live or cached.live)

        asyncio.run(test())
