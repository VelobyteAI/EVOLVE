"""Exercise admission evidence independently of the Python gain classifier."""

import shutil
import unittest

from tests.test_admission import saving
from tests.test_library import coverage, fixed
from verified_serving.admission import assess
from verified_serving.formal.check import check
from verified_serving.formal.gains import script
from verified_serving.library import BudgetExceeded, Catalog, Invalid, identity


def relation(a, b, **fields):
    return dict(kind="equal", left=identity(a), right=identity(b), **fields)


def checked(before, after, *, gains=None):
    gains = assess(before, after) if gains is None else gains
    evidence = check(after, keys=gains, include_kernel=False, admission=(before.id, gains))
    assert "Gains.lean" in evidence["files"]
    assert evidence["admission"]["previous"] == before.id
    return evidence


class RunCompression(unittest.TestCase):
    def test_exact_roundtrip_over_skips_and_multidimensional_coordinates(self):
        import random

        from verified_serving.formal.ground import runs

        rng = random.Random(183)
        for width in range(1, 7):
            points = [tuple(rng.randrange(-32, 32) for _ in range(width)) for _ in range(100)]
            points.extend(tuple((j - 2) * i for j in range(width)) for i in range(200))
            groups = list(runs(points + points))
            actual = [
                tuple(x + i * d for x, d in zip(first, step, strict=True))
                for first, step, count in groups
                for i in range(count)
            ]
            self.assertEqual(actual, sorted(set(points)))


@unittest.skipUnless(shutil.which("lean"), "Checking Lean gain witnesses requires the pinned checker")
class Gains(unittest.TestCase):
    def test_reject_interior_of_serialized_run_even_if_given_wrong_gain(self):
        old = Catalog.empty().extend(fixed(f"original{i}", i) for i in range(101, 201))
        item = fixed("newfamily", "$n", parameters={"n": dict(min=11, max=300, default=150)})
        key = identity(item)
        new = old.extend([item])
        gains = {key: dict(kind="generalize")}
        body, _ = script(new, gains, old.id, gains)
        self.assertIn("i < 100", body)
        self.assertEqual(body.count("theorem run_"), 1)
        with self.assertRaisesRegex(Invalid, "Lean verification failed"):
            checked(old, new, gains=gains)

    def test_disconnect_and_new_guard(self):
        a, b, c = (fixed(name, size) for name, size in [("a", 10), ("b", 20), ("c", 30)])
        before = Catalog.empty().extend([a, b, c, relation(a, b), relation(b, c, when=["batch.one"])])
        bridge = relation(a, c)
        self.assertEqual(checked(before, before.extend([bridge]))["checked"], [identity(bridge)])
        # In this context the older guard *is* satisfied. Even if the
        # classifier accepted another edge, there is no separating cut.
        old = relation(a, c, when=["batch.one"])
        with self.assertRaisesRegex(Invalid, "Lean verification failed"):
            checked(before, before.extend([old]), gains={identity(old): dict(kind="equal")})

    def test_rejects_claim_of_new_point_without_classifier(self):
        before = Catalog.bundled()
        old = before.get(before.family("prefill.fixed").id)
        same = saving(old, "already.selectable", 1024)
        after = before.extend([same])
        fake = {identity(same): dict(kind="fewer-prompt-steps")}
        with self.assertRaisesRegex(Invalid, "Lean verification failed"):
            checked(before, after, gains=fake)

    def test_decompose_and_combine(self):
        head = dict(
            kind="rewrite",
            name="route",
            match=["route"],
            plan=[dict(op="assign", args=dict(policy="round_robin"))],
        )
        tail = fixed("part", 100)
        whole = dict(
            kind="rewrite", name="whole", match=["route", "prefill"], plan=head["plan"] + tail["plan"]
        )
        before = Catalog.empty().extend([whole])
        parts = dict(whole, name="parts", plan=[dict(use=identity(f), args={}) for f in (head, tail)])
        checked(before, before.extend([head, tail, parts, coverage(whole, parts)]))

        first, second = fixed("first", 1), fixed("second", 2)
        both = fixed("both", "$n", parameters=dict(n=dict(min=1, max=2, default=1)))
        old = Catalog.empty().extend([first, second])
        checked(old, old.extend([both, coverage(first, both, n=1), coverage(second, both, n=2)]))

    def test_baseline_and_gain_budget_are_mandatory(self):
        before = Catalog.bundled()
        old = before.get(before.family("prefill.fixed").id)
        addition = saving(old, "stronger", 768)
        after = before.extend([addition])
        gain = assess(before, after)
        with self.assertRaisesRegex(Invalid, "another base"):
            script(after, gain, after.id, gain)
        with self.assertRaises(BudgetExceeded):
            script(after, gain, before.id, gain, budget=20)
        receipt = checked(before, after)
        self.assertGreater(receipt["obligations"], 4)
