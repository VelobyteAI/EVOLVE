import os
import unittest

from evolve.admission import assess
from evolve.formal.program import examples
from evolve.library import Catalog, Invalid
from evolve.probe import verified
from evolve.providers.reference import Reference
from evolve.runtime.trials import bind

from tests.test_policies import choice


class DecisionTable(unittest.TestCase):
    def setUp(self):
        self.base = Catalog.bundled()
        item = choice(self.base)
        item["parameters"]["threshold"] = dict(min=1, max=65536, default=1024)
        item["plan"][0]["rattle"]["body"] = [
            "if position > threshold && remaining > 1 && budget > 1 { 2 } else { 1 }"
        ]
        self.points = [
            dict(remaining=4, position=128, pressure=3, result=1),
            dict(remaining=4, position=4096, pressure=3, result=2),
        ]
        item["trial"]["workload"] = dict(points=self.points, alternatives=dict(threshold=8192))
        self.record = item

    def test_alternate_must_preserve_every_static_argument(self):
        for explicit in (False, True):
            proposal = choice(self.base)
            proposal["parameters"]["threshold"] = dict(choices=[3, 6], default=3)
            proposal["plan"][0]["args"]["policy"] = [
                "if",
                ["eq", "$threshold", 3],
                "round_robin",
                "least_loaded",
            ]
            if explicit:
                proposal["trial"]["workload"] = dict(
                    points=[
                        dict(remaining=4, position=15, pressure=x, result=y) for x, y in [(1, 1), (4, 2)]
                    ],
                    alternatives={"threshold": 6},
                )
            with self.subTest(explicit=explicit), self.assertRaisesRegex(Invalid, "Show a decision"):
                self.base.extend([proposal])

    def test_fixed_pressure(self):
        cat = self.base.extend([self.record])
        family = cat.family(self.record["name"])
        rows = examples(family, self.record["trial"])
        self.assertEqual([x.result for x in rows], [1, 2, 1])
        self.assertEqual(rows[-1].inputs[-1], 8192)
        exp = bind(cat, [Reference(), Reference()], family.id, prompt=[1, 2, 3], concurrency=2)
        self.assertEqual(exp.concurrency, 2)
        self.assertEqual(exp.candidate.choices[0].entry, family.id)
        with self.assertRaisesRegex(Invalid, "prompt and concurrency"):
            bind(cat, [Reference()], family.id)

    def test_reject_bad_points_or_unwitnessed_change(self):
        original = self.points[1]
        for change in [
            dict(position=128, result=1),
            dict(pressure=0),
            dict(position=False),
            dict(result=3),
            dict(extra=1),
            dict(result=1),
        ]:
            self.points[1] = dict(original, **change)
            with self.subTest(change=change), self.assertRaises(Invalid):
                self.base.extend([self.record])
        self.points[1] = original
        for value in [1024, 1025, 65537, False]:
            self.record["trial"]["workload"]["alternatives"]["threshold"] = value
            with self.subTest(value=value), self.assertRaises(Invalid):
                self.base.extend([self.record])

    @unittest.skipUnless(os.environ.get("EVOLVE_RATTLE_SDK"), "Install the Rattle proof kit")
    def test_real_native_table(self):
        cat = self.base.extend([self.record])
        gains = assess(self.base, cat)
        _, execution = verified(cat, keys=gains, admission=(self.base.id, gains))
        self.assertEqual(execution["programs"]["witnesses"], 3)
