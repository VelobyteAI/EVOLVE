import copy
import unittest

from evolve.admission import Review, assess
from evolve.formal.program import examples
from evolve.library import Catalog, Invalid
from evolve.library.algorithm import BOUND
from evolve.library.scalar import analyze, evaluate


def choice(base):
    return dict(
        kind="rewrite",
        name="placement.cooperative",
        match=["route"],
        parameters={"threshold": dict(min=1, max=256, default=3)},
        plan=[
            dict(
                op="assign",
                args={"policy": "round_robin"},
                rattle={
                    "inputs": {"threshold": "$threshold"},
                    "body": ["if pressure > threshold && budget > 1 && remaining > 1 { 2 } else { 1 }"],
                },
            )
        ],
        trial=dict(
            baseline=base.family("placement").id,
            baseline_parameters={"selection": "round_robin"},
            parameters={},
            objective="adaptive",
            workload=dict(remaining=4, position=15, first=1, second=4, first_result=1, second_result=2),
        ),
    )


class Policies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Catalog.bundled()

    def setUp(self):
        self.item = choice(self.base)
        self.policy = self.item["plan"][0]["rattle"]

    def candidate(self):
        return self.base.extend([self.item])

    def test_program_and_axes_are_immediately_searchable(self):
        library = self.candidate()
        (gain,) = assess(self.base, library).values()
        self.assertEqual(gain["kind"], "adaptive")
        family = library.family(self.item["name"])
        self.assertIn("threshold", family.describe()["parameters"])
        self.assertTrue(any(hit.family.id == family.id for hit in library.search().match(["route"])))
        cases = examples(family, self.item["trial"])
        self.assertGreaterEqual(len(cases), 3)
        definition, helpers = analyze(family.calls[0].algorithm, BOUND)
        for w in cases:
            self.assertEqual(w.result, evaluate(definition, helpers, w.inputs))

    def test_renaming_cannot_earn_new_admission(self):
        approved = self.candidate()
        candidate = copy.deepcopy(self.item)
        candidate["name"] = "placement.named"
        impl = candidate["plan"][0]["rattle"]
        impl["inputs"] = {"level": "$threshold"}
        impl["body"] = [impl["body"][0].replace("threshold", "level").replace("1 }", "(1) }")]
        with self.assertRaisesRegex(Review, "Reuse the existing algorithm"):
            assess(approved, approved.extend([candidate]))

    def test_preflight_rejects_unreachable_or_ignored_knobs(self):
        self.policy["body"] = ["if pressure > 3 && budget > 1 && remaining > 1 { 2 } else { 1 }"]
        with self.assertRaisesRegex(Invalid, "Unused program argument"):
            self.candidate()
        self.policy["body"] = [
            "if pressure > 3 && threshold > 0 && budget > 1 && remaining > 1 { 2 } else { 1 }"
        ]
        with self.assertRaisesRegex(Invalid, "Show a decision"):
            self.candidate()
        self.policy["body"] = ["if pressure > 2 && budget > 1 && remaining > 1 { 2 } else { threshold }"]
        with self.assertRaisesRegex(Invalid, "Incorrect adaptive witness"):
            self.candidate()

    def test_unknown_operation_and_comments_rejected_during_parsing(self):
        for value in [
            "unknown(threshold)",
            "1 /* text */",
            "// hidden",
            "other::helper(threshold)",
            "let x = 0; threshold",
            "if forbidden { threshold } else { 1 }",
        ]:
            self.policy["body"] = [value]
            with self.subTest(value=value), self.assertRaises(Invalid):
                self.candidate()
