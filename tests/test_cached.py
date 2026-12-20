import asyncio
import unittest
from importlib.util import find_spec

from tests.test_serving import selected
from verified_serving.library import Catalog
from verified_serving.providers.models import example, tiny
from verified_serving.runtime.contract import Invocation, Ticket
from verified_serving.runtime.fleet import Fleet


@unittest.skipUnless(find_spec("torch") and find_spec("transformers"), "Install the models extra")
class CachedTests(unittest.TestCase):
    def test_committed_cache_survives(self):
        import torch

        original = example()
        prompt = (1, 2, 3, 4)
        history = [*prompt]
        with torch.inference_mode():
            for _ in range(16):
                token = int(original(torch.tensor([history]))[0, -1].argmax().item())
                history.append(token)
        expected = tuple(history[len(prompt) :])

        def partial(tokens, k):
            index = len(tokens) - len(prompt)
            if 0 <= index < len(expected) - 1:
                # Always get one right, then deliberately propose the wrong token.
                return (expected[index], (expected[index + 1] + 1) % 64, 3, 4)[:k]
            return ()

        async def check(device, mode):
            source, destination = [tiny(cache=mode, drafter=partial, device=device) for _ in range(2)]
            row = Invocation(Ticket(0, 0, 0, 0), None, prompt, 0, frozenset())
            (prefill,) = await source.step((row,))
            issued = Invocation(Ticket(0, 0, 0, 4), prefill.state, (), 5, frozenset())
            (result,) = await source.step((issued,))
            self.assertEqual(result.tokens, expected[:2])
            self.assertEqual(source.rejected_slots, 3)
            self.assertTrue(all(t.shape[2] == 6 for t in result.state.tensors))
            self.assertTrue(all(t.shape[2] == 4 for t in prefill.state.tensors))
            data = await source.export(result.state)
            copied = await destination.restore(data, 6)
            self.assertEqual(copied.tokens, tuple(history[:6]))
            self.assertEqual(copied.next_token, expected[2])
            if mode == "copy":
                self.assertGreater(len(data), 32)
                self.assertTrue(
                    all(
                        torch.equal(x, y) for x, y in zip(copied.tensors, result.state.tensors, strict=True)
                    )
                )
            else:
                self.assertEqual(len(data), 32)
                self.assertEqual(copied.prompt_length, len(prompt))
            source.release(prefill.state)
            source.release(result.state)
            destination.release(copied)
            workers = [source, destination]
            catalog = Catalog.bundled()
            async with Fleet(catalog, workers, selected(catalog, workers, move=True)) as fleet:
                self.assertEqual(await fleet.generate(prompt, limit=16), expected)
                self.assertEqual(await fleet.generate(prompt, limit=10, stop=[expected[0]]), expected[:1])
            self.assertFalse(source.live or destination.live)

        for device in ["cpu"] + (["cuda"] if torch.cuda.is_available() else []):
            for mode in ("copy", "reconstruct"):
                with self.subTest(device=device, mode=mode):
                    asyncio.run(check(device, mode))
