import asyncio
import unittest
from importlib.util import find_spec

from tests import fixture
from tests.test_serving import selected
from verified_serving.library import Catalog, Invalid
from verified_serving.providers.models import tiny
from verified_serving.providers.stateful import StatefulStep
from verified_serving.runtime.contract import Invocation, Ticket
from verified_serving.runtime.fleet import Fleet


def work(offset, state=None, prompt=(), grant=0, request=1):
    return Invocation(Ticket(request, 0, 0, offset), state, prompt, grant, frozenset())


@unittest.skipUnless(find_spec("torch"), "Install the models extra")
class TensorState(unittest.TestCase):
    def test_export_and_borrowed_state(self):
        import torch

        target = tiny("tiny-state", drafter="ngram", capture=True)
        self.assertEqual(len(target.capture.inputs), 3)
        self.assertEqual(len(target.capture.outputs), 3)
        self.assertEqual(target.state_layout()["position"]["shape"], ())
        self.assertIn("memory.hidden", [s.name for s in target.contract.states])

        async def check():
            a, b = await target.step((work(0, prompt=(1, 2)), work(0, prompt=(3, 4, 5), request=2)))
            self.assertEqual(a.state.fields["position"].item(), 2)
            self.assertEqual(b.state.fields["position"].item(), 3)
            saved = a.state.fields["hidden"].clone()
            left, right = await target.step(
                (work(2, a.state, grant=8), work(3, b.state, (7, 11), request=2))
            )
            self.assertTrue(torch.equal(saved, a.state.fields["hidden"]))
            self.assertEqual(left.state.fields["position"].item(), 2 + len(left.tokens))
            self.assertEqual(right.state.fields["position"].item(), 5)
            replay = await target.restore(await target.export(left.state), 2 + len(left.tokens))
            self.assertEqual(replay.tokens, left.state.tokens)
            self.assertEqual(replay.next_token, left.state.next_token)
            self.assertEqual(replay.fields["position"].item(), left.state.fields["position"].item())
            for result in (a, b, left, right):
                target.release(result.state)
            target.release(replay)
            self.assertFalse(target.live)

        asyncio.run(check())

    def test_state_shape_and_mutation(self):
        import torch

        class BadShape(torch.nn.Module):
            def forward(self, tokens, state):
                return torch.zeros((tokens.shape[0], 2)), {"h": state["h"][:, :1]}

        class Mutation(torch.nn.Module):
            def forward(self, tokens, state):
                scores = state["h"].add_(1.0)
                return scores, {"h": scores}

        settings = dict(name="custom", revision="v1", vocabulary=2, context=32, capacity=2)
        with self.assertRaisesRegex(Invalid, "extent"):
            StatefulStep(BadShape(), {"h": torch.ones(2)}, **settings)
        with self.assertRaisesRegex(Invalid, "mutates"):
            StatefulStep(Mutation(), {"h": torch.ones(2)}, capture=True, **settings)

    def test_cpu_and_accelerated_replay(self):
        import torch

        lib = Catalog.bundled()
        cpu = tiny("tiny-state", drafter="ngram")
        target = "cuda" if torch.cuda.is_available() else "cpu"
        peer = tiny("tiny-state", drafter="repeat", device=target)
        plan = selected(lib, [cpu, peer], move=True)
        prompts = [(1, 2, 3), (4, 5, 6, 7), (9,), (3, 2, 1) * 4]

        def reference(prompt):
            state = {k: v.unsqueeze(0) for k, v in cpu.initial.items()}
            result = []
            with torch.inference_mode():
                for token in prompt:
                    logits, state = cpu.module(torch.tensor([token]), state)
                for _ in range(16):
                    token = int(logits.argmax(-1).item())
                    result.append(token)
                    logits, state = cpu.module(torch.tensor([token]), state)
            return tuple(result)

        async def check():
            async with (
                fixture.controller() as control,
                Fleet(lib, [cpu, peer], plan, controller=control) as fleet,
            ):
                expected = [reference(p) for p in prompts]
                tokens = await asyncio.gather(*(fleet.generate(p, limit=16) for p in prompts))
                self.assertEqual(tokens, expected)
                self.assertEqual(fleet.metrics["transfers"], len(prompts))
            self.assertFalse(cpu.live or peer.live)

        asyncio.run(check())
