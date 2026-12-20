import os
import random
import struct
import subprocess
import unittest

from evolve.library import Catalog
from evolve.providers.reference import Reference
from evolve.runtime.controller import Rattle, line
from evolve.runtime.fleet import Fleet, capabilities, default_plan


class Framing(unittest.TestCase):
    def test_generated_limits(self):
        from pathlib import Path

        from evolve.formal.boundary import emit

        path = Path(__file__).resolve().parents[1] / "native/rattle/limits/src/lib.rt"
        self.assertEqual(emit(Reference().contract), path.read_text())

    def test_columns(self):
        self.assertEqual(line(2, 4, 3, 5, 7), struct.pack("<9Q", 2, 4, 3, 5, 7, 0, 0, 0, 0))
        with self.assertRaises(ValueError):
            line(-1)


@unittest.skipUnless(os.environ.get("VS_CONTROLLER"), "Compile the Rattle controller")
class Policy(unittest.IsolatedAsyncioTestCase):
    async def test_policy_differential_stream(self):
        async with Rattle(os.environ["VS_CONTROLLER"]) as policy:
            rng = random.Random(310)
            decisions = []
            for _ in range(1024):
                a, n, limit, ctx = (rng.randrange(60) for _ in range(4))
                next_value = a + n if n and n <= limit and a + n <= ctx else 0
                decisions.extend(
                    [
                        ((1, n, limit), min(n, limit)),
                        ((2, a, n, limit, ctx), next_value),
                        ((4, a, n, 0, 0), a < n),
                        ((5, 1, 0, 0, 0, n, limit), 0 < n <= limit),
                        ((6, 1, 1, 1, a, n), a == n),
                    ]
                )
            decisions.extend([((2, 2**64 - 1, 1, 1, 2**64 - 1), 0), ((3, 1, 2, 3, 4, 1, 2, 2, 4), 0)])
            await policy.check(decisions)
            self.assertEqual(policy.checked, len(decisions))

    async def test_agreement_on_full_boundary(self):
        rng = random.Random(78392)
        high = 2**64 - 1
        decisions = []
        for _ in range(1024):
            a, b, c, d, e, f = (rng.choice([0, 1, 2, high - 1, high]) for _ in range(6))
            fresh, past = rng.randrange(2), rng.randrange(2)
            commit = (a > 0 and b == c == 0) or (a == 0 and 0 < c <= b)
            moves = a < high and b != c and b < d and c < d and 0 < e <= f
            decisions.extend(
                [
                    ((7, a, b, c), a > 0 and b > 0 and a + b <= c),
                    ((8, a, b), 0 < a <= b),
                    ((9, a, b, c, fresh, past), commit and fresh and not past),
                    ((10, a, b, c, d, e, f), a + 1 if moves else 0),
                ]
            )
        async with Rattle(os.environ["VS_CONTROLLER"]) as policy:
            await policy.check(decisions)
            self.assertEqual(policy.checked, 4096)

    async def test_disagreement_disables_controller_immediately(self):
        async with Rattle(os.environ["VS_CONTROLLER"]) as policy:
            with self.assertRaisesRegex(ValueError, "disagreement"):
                await policy.check([((2, 0, 1, 1, 5), 0)])
            self.assertFalse(policy.ready)
            with self.assertRaisesRegex(ValueError, "unavailable"):
                await policy.check([((1, 2, 3), 2)])

    async def test_malformed_input_ends_controller(self):
        for data in (line(1, 1, 2, 9), line(4, 0, 5, 2, 0), b"7 1 2 3\n", line(19)):
            result = subprocess.run(
                [os.environ["VS_CONTROLLER"]], input=data, capture_output=True, timeout=5
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    async def test_delivered_values_and_status(self):
        header = line(11, 2, 1, 3, 1, 2, 1, 3, 1)
        meta = line(0, 3, 12, 256, 1, 0, 3)
        payload = struct.pack("<3Q", 9, 10, 11)

        def request(data):
            return subprocess.run([os.environ["VS_CONTROLLER"]], input=data, capture_output=True, timeout=5)

        valid = request(header + meta + payload)
        self.assertEqual(valid.returncode, 0)
        self.assertEqual(valid.stdout, struct.pack("<4Q", 4, 9, 10, 11))
        ending = header + line(0, 3, 12, 256, 1, 0, 3, 2) + payload
        terminal = request(ending + struct.pack("<2Q", 3, 11))
        self.assertEqual(terminal.returncode, 0)
        self.assertEqual(terminal.stdout, valid.stdout)
        for bad in (
            ending + struct.pack("<2Q", 10, 11),
            ending + struct.pack("<2Q", 1, 9),
            ending + struct.pack("<Q", 3),
            header + line(0, 3, 12, 256, 1, 0, 3, 65537) + payload,
            header + meta + struct.pack("<3Q", 256, 10, 11),
            header + meta + payload[:-2],
            line(11, 2, 1, 2, 1, 2, 1, 3, 1) + meta + payload,
            header + line(0, 3, 12, 256, 1, 1, 3) + payload,
            header + line(0, 3, 12, 256, 0, 0, 3) + payload,
        ):
            result = request(bad)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    async def test_end_to_end(self):
        catalog = Catalog.bundled()
        workers = [Reference(), Reference(drafter="repeat")]
        plan = default_plan(catalog, migrate=True, context=capabilities(workers))
        async with Rattle(os.environ["VS_CONTROLLER"]) as policy:
            async with Fleet(catalog, workers, plan, controller=policy) as fleet:
                tokens = await fleet.generate([1, 2, 3], limit=8)
                self.assertEqual(tokens, (180, 233, 67, 215, 191, 15, 175, 239))
                self.assertGreater(policy.checked, 8)
